package dev.meshram.lan;
import android.app.*;
import android.os.*;
import android.net.*;
import android.view.*;
import android.widget.*;
import android.graphics.Typeface;
import java.io.*;
import android.content.Intent;
import java.net.*;
import java.util.concurrent.*;

public final class Main extends Activity {
    LinearLayout body;
    EditText address;
    Button start,accept,stop;
    TextView status;
    Button pick,remove;
    volatile boolean importing,cancel;
    File shard(){return new File(getNoBackupFilesDir(),"phone.bin");}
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
        text("A story in 16 tokens",26).setTypeface(Typeface.DEFAULT_BOLD);
        text("SmolLM2-135M · Apache 2.0. Import a 142 MB private copy. Run layers 10–29 for “Once upon a time,” on trusted Wi-Fi. Shares activations, timing and memory readings.",16);
        address=new EditText(this); address.setHint("Laptop Wi-Fi IPv4");
        address.setSingleLine(); address.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789."));
        address.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        body.addView(address);
        pick=button("Import Story-Phone.bin",v->{
            Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("*/*").putExtra(Intent.EXTRA_LOCAL_ONLY,true);
            try{startActivityForResult(i,41);}catch(Exception e){status.setText("No local file picker available.");}
        });
        remove=button("Delete private model copy",v->finishSession(shard().delete()?"Private copy deleted":"No file removed"));
        start=button("Connect for this task",v->begin());
        status=text("Ready · Android 10+\nLeaving this screen stops the test.",15);
        status.setTypeface(Typeface.MONOSPACE);
        accept=button("All 16 groups match · Allow once",v->{
            Session s=current;
            if(s!=null && s.waiting){s.ok=true; s.gate.countDown();}
            accept.setVisibility(View.GONE);
        });
        stop=button("Stop and disconnect",v->finishSession("Stopped"));
        finishSession("Leaving this screen stops the test.");
    }
    protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=41 || result!=RESULT_OK || data==null || data.getData()==null ||
                !"content".equals(data.getData().getScheme()) || current!=null || importing)return;
        importing=true;cancel=false;
        pick.setEnabled(false);start.setEnabled(false);remove.setEnabled(false);
        stop.setVisibility(View.VISIBLE);status.setText("Checking file and copying to private storage…");
        new Thread(()->{
            File tmp=null;
            try{
                if(getNoBackupFilesDir().getUsableSpace()<Story.LENGTH+256L*Worker.M)
                    throw new IOException();
                tmp=File.createTempFile("story",".part",getNoBackupFilesDir());
                long deadline=SystemClock.elapsedRealtime()+60000;
                try(InputStream src=getContentResolver().openInputStream(data.getData());
                    OutputStream out=new FileOutputStream(tmp)){
                    Story.verify(src,out,()->{if(cancel||SystemClock.elapsedRealtime()>deadline)throw new IOException();});
                }
                if(cancel || !tmp.renameTo(shard()))throw new IOException();
                runOnUiThread(()->{importing=false;finishSession("Model verified · ready to pair");});
            }catch(Exception e){
                if(tmp!=null)tmp.delete();
                runOnUiThread(()->{importing=false;finishSession("Import stopped. Check file, checksum and free space.");});
            }
        },"import").start();
    }
    protected void onPause(){finishSession("Stopped · App left foreground"); super.onPause();}
    void finishSession(String msg){
        if(importing){cancel=true;status.setText("Stopping import…");return;}
        Session s=current; current=null;
        if(s!=null){s.gate.countDown(); try{s.raw.close();}catch(IOException ignored){}}
        status.setText(msg); accept.setVisibility(View.GONE); stop.setVisibility(View.GONE);
        start.setEnabled(shard().length()==Story.LENGTH);
        pick.setEnabled(true); remove.setEnabled(shard().exists()); address.setEnabled(true);
    }
    void begin(){
        String ip=address.getText().toString().trim();
        if(!ip.matches("([0-9]{1,3}\\.){3}[0-9]{1,3}")){status.setText("Enter a numeric Wi-Fi IPv4 address.");return;}
        Session s=new Session(ip); current=s;
        getSystemService(android.view.inputmethod.InputMethodManager.class).hideSoftInputFromWindow(address.getWindowToken(),0);
        start.setEnabled(false); pick.setEnabled(false); remove.setEnabled(false); address.setEnabled(false);
        stop.setVisibility(View.VISIBLE); status.setText("Checking Wi-Fi and available resources…");
        status.postDelayed(()->{if(current==s)finishSession("Timed out. Restart both devices’ tests.");},165000);
        new Thread(s,"one-task").start();
    }
    final class Session implements Runnable,Worker.UI {
        final Socket raw=new Socket();
        final CountDownLatch gate=new CountDownLatch(1);
        volatile boolean ok,waiting;
        final String ip;
        int thermal;
        long available;
        Network wifi;
        InetAddress dest;
        String problem="Check Wi-Fi, laptop address and subnet. Disable VPN for this test.";
        Session(String ip){this.ip=ip;}
        public long available(){return available;}
        public void progress(int step){
            post(()->status.setText("Running layers 10–29 · step "+step+" / 20"));
        }
        void post(Runnable r){runOnUiThread(()->{if(current==this)r.run();});}
        public boolean compare(String hash){
            problem="Pairing cancelled or expired.";
            waiting=true;
            post(()->{
                status.setText("Compare every group\n"+hash.replaceAll("(.{4})","$1 ").trim());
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
        public void boundary() throws IOException {
            guard();
            if(available>=1024L*Worker.M && thermal<PowerManager.THERMAL_STATUS_MODERATE)return;
            post(()->status.setText("Waiting for cooling or memory…"));
            int good=0;
            for(int i=0;i<12;i++){
                SystemClock.sleep(250);guard();
                good=(available>=1100L*Worker.M && thermal<PowerManager.THERMAL_STATUS_MODERATE)?good+1:0;
                if(good==2)return;
            }
            problem="Stopped · temperature or memory did not recover";throw new IOException();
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
            thermal=getSystemService(PowerManager.class).getCurrentThermalStatus();
            long required=Math.max(896L*Worker.M,mem.threshold+256L*Worker.M);
            if(!Process64() || Runtime.getRuntime().maxMemory()-Worker.heap()<32L*Worker.M ||
               Debug.getNativeHeapAllocatedSize()>192L*Worker.M ||
               mem.lowMemory || available<required || battery<25 || battery>100 ||
               thermal>=PowerManager.THERMAL_STATUS_SEVERE){
                problem="Safety stop. Need 64-bit ARM, cool phone, ≥25% battery, heap headroom. Free "+available/Worker.M+" MiB, need "+required/Worker.M+" MiB.";
                throw new IOException();
            }
        }
        boolean Process64(){
            return android.os.Process.is64Bit() && java.util.Arrays.asList(Build.SUPPORTED_64_BIT_ABIS).contains("arm64-v8a");
        }
        public void run(){
            try{
                dest=InetAddresses.parseNumericAddress(ip);
                wifi=getSystemService(ConnectivityManager.class).getActiveNetwork();
                if(wifi==null)throw new IOException();
                guard();
                if(available<1200L*Worker.M || thermal>=PowerManager.THERMAL_STATUS_MODERATE){
                    problem="Start with a cool phone and ≥1200 MiB free RAM.";throw new IOException();
                }
                wifi.bindSocket(raw);
                problem="Connection failed. Check laptop, private firewall and both clocks.";
                String msg=Worker.run(raw,dest,shard(),this);
                post(()->finishSession(msg));
            }catch(OutOfMemoryError | Worker.Pressure e){post(()->finishSession("Heap limit. Stop and close other apps."));}
            catch(Exception e){post(()->finishSession(problem));}
            finally{try{raw.close();}catch(IOException ignored){}}
        }
    }
}
