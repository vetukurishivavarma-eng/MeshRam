package dev.meshram.lan;
import android.app.*;
import android.os.*;
import android.net.*;
import android.view.*;
import android.widget.*;
import android.graphics.Typeface;
import java.io.IOException;
import java.net.*;
import java.util.concurrent.*;

public final class Main extends Activity {
    LinearLayout body;
    EditText address;
    Button start,accept,stop;
    TextView status;
    Spinner sizes;
    static final int[] OPTIONS={4,8,16,32,64};
    volatile Session current;

    int dp(int v){return (int)(v*getResources().getDisplayMetrics().density);}
    TextView text(String msg,int size){
        TextView v=new TextView(this);
        v.setText(msg); v.setTextSize(size); v.setTextColor(0xff133e39);
        v.setPadding(0,dp(5),0,dp(5)); body.addView(v); return v;
    }
    Button button(String msg,View.OnClickListener click){
        Button b=new Button(this); b.setText(msg); b.setAllCaps(false);
        b.setOnClickListener(click); body.addView(b); return b;
    }
    public void onCreate(Bundle state){
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll=new ScrollView(this);
        scroll.setBackgroundColor(0xfff3f7f3);
        body=new LinearLayout(this); body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(22),dp(46),dp(22),dp(54)); scroll.addView(body);
        setContentView(scroll);
        text("MESHRAM     /     LAN ALPHA",13).setTypeface(Typeface.DEFAULT_BOLD);
        text("Keep weights on phone",26).setTypeface(Typeface.DEFAULT_BOLD);
        text("Trusted Wi-Fi only. Three passes on one selected weight block, plus tiny digit scores. Shares results, timing, free RAM and heap measurements. No Windows RAM expansion.",16);
        address=new EditText(this); address.setHint("Laptop Wi-Fi IPv4");
        address.setSingleLine(); address.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789."));
        address.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        body.addView(address);
        sizes=new Spinner(this);
        sizes.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,
            new String[]{"4 MiB · start here","8 MiB","16 MiB","32 MiB","64 MiB"}));
        body.addView(sizes);
        start=button("Connect for this task",v->begin());
        status=text("Ready · Android 10+\nLeaving this screen stops the test.",15);
        status.setTypeface(Typeface.MONOSPACE);
        accept=button("All 16 groups match · Allow once",v->{
            Session s=current;
            if(s!=null && s.waiting){s.ok=true; s.gate.countDown();}
            accept.setVisibility(View.GONE);
        });
        stop=button("Stop and disconnect",v->finishSession("Stopped"));
        finishSession("Ready · Leaving this screen stops the test.");
    }
    protected void onPause(){finishSession("Stopped · App left foreground"); super.onPause();}
    void finishSession(String msg){
        Session s=current; current=null;
        if(s!=null){s.gate.countDown(); try{s.raw.close();}catch(IOException ignored){}}
        status.setText(msg); accept.setVisibility(View.GONE); stop.setVisibility(View.GONE);
        start.setEnabled(true); sizes.setEnabled(true); address.setEnabled(true);
    }
    void begin(){
        String ip=address.getText().toString().trim();
        if(!ip.matches("([0-9]{1,3}\\.){3}[0-9]{1,3}")){status.setText("Enter a numeric Wi-Fi IPv4 address.");return;}
        Session s=new Session(ip,OPTIONS[sizes.getSelectedItemPosition()]); current=s;
        getSystemService(android.view.inputmethod.InputMethodManager.class).hideSoftInputFromWindow(address.getWindowToken(),0);
        start.setEnabled(false); sizes.setEnabled(false); address.setEnabled(false);
        stop.setVisibility(View.VISIBLE); status.setText("Checking Wi-Fi and available resources…");
        status.postDelayed(()->{if(current==s)finishSession("Timed out. Restart both devices’ tests.");},100000);
        new Thread(s,"one-task").start();
    }
    final class Session implements Runnable,Worker.UI {
        final Socket raw=new Socket();
        final CountDownLatch gate=new CountDownLatch(1);
        volatile boolean ok,waiting;
        final String ip;
        final int size;
        long available;
        Network wifi;
        InetAddress dest;
        String problem="Check Wi-Fi, laptop address and subnet. Disable VPN for this test.";
        Session(String ip,int size){this.ip=ip;this.size=size;}
        public long available(){return available;}
        public void progress(int step){
            post(()->status.setText(size+" MiB held on phone · pass "+step+" / 3"));
        }
        void post(Runnable r){runOnUiThread(()->{if(current==this)r.run();});}
        public boolean compare(String hash){
            problem="Pairing cancelled or expired.";
            waiting=true;
            post(()->{
                status.setText("Allow "+size+" MiB? Compare all groups\n"+hash.replaceAll("(.{4})","$1 ").trim());
                accept.setVisibility(View.VISIBLE);
            });
            try{return gate.await(40,TimeUnit.SECONDS)&&ok&&current==this;}
            catch(InterruptedException e){return false;}
            finally{waiting=false;}
        }
        public void code(String code){
            problem="Approval expired, cancelled or result unverified.";
            post(()->status.setText("Enter on your laptop within 40s\n"+code));
        }
        public void guard() throws IOException {
            if(current!=this) throw new IOException();
            ConnectivityManager cm=getSystemService(ConnectivityManager.class);
            NetworkCapabilities caps=cm.getNetworkCapabilities(wifi);
            LinkProperties props=cm.getLinkProperties(wifi);
            boolean local=false;
            if(props!=null) for(LinkAddress a:props.getLinkAddresses())
                local|=Worker.local(dest.getAddress(),a.getAddress().getAddress(),a.getPrefixLength());
            if(!local || !wifi.equals(cm.getActiveNetwork()) || caps==null ||
                !caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN))
                throw new IOException();
            ActivityManager.MemoryInfo mem=new ActivityManager.MemoryInfo();
            getSystemService(ActivityManager.class).getMemoryInfo(mem);
            int battery=getSystemService(BatteryManager.class).getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);
            available=mem.availMem;
            long required=Math.max(384L*Worker.M,mem.threshold+128L*Worker.M)+size*2L*Worker.M;
            if(mem.lowMemory || mem.availMem<required || battery<20 || battery>100 ||
                getSystemService(PowerManager.class).getCurrentThermalStatus()>=PowerManager.THERMAL_STATUS_MODERATE){
                problem="Safety stop. Need cool phone and ≥20% battery. Available "+available/Worker.M+" MiB, need "+required/Worker.M+" MiB.";throw new IOException();
            }
        }
        public void run(){
            try{
                dest=InetAddresses.parseNumericAddress(ip);
                wifi=getSystemService(ConnectivityManager.class).getActiveNetwork();
                if(wifi==null)throw new IOException();
                guard();
                wifi.bindSocket(raw);
                problem="Connection failed. Check laptop, private firewall and both clocks.";
                String msg=Worker.run(raw,dest,size,this);
                post(()->finishSession(msg));
            }catch(OutOfMemoryError | Worker.Pressure e){post(()->finishSession("Heap limit. Close apps or choose a smaller block."));}
            catch(Exception e){post(()->finishSession(problem));}
            finally{try{raw.close();}catch(IOException ignored){}}
        }
    }
}
