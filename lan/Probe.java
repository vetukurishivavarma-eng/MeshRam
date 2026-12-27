package dev.meshram.lan;
import java.net.*;
import java.io.*;

public class Probe {
    public static void main(String[] args) throws Exception {
        byte[] a={(byte)192,(byte)168,2,15},b=a.clone();
        b[3]=10;
        assert Worker.local(a,b,24);
        assert !Worker.local(a,a,24);
        b[2]=3;
        assert !Worker.local(a,b,16);
        assert !Worker.local(new byte[]{8,8,8,8},new byte[]{8,8,8,9},24);
        String[] patterns={"1111110","0110000","1101101","1111001","0110011","1011011","1011111","1110000","1111111","1111011"};
        for(int i=0;i<10;i++) for(int mask=0;mask<128;mask++){
            byte[] x=new byte[7];
            for(int j=0;j<7;j++)x[j]=(byte)((patterns[i].charAt(j)-48)*90+10*((mask>>j)&1));
            int[] scores=Worker.logits(x);
            for(int j=0;j<10;j++) if(i!=j)assert scores[i]>scores[j];
        }
        try(Socket s=new Socket()){
            String msg=Worker.run(s,InetAddress.getByName("127.0.0.1"),args[0].matches("[0-9]+")?Integer.parseInt(args[0]):4,new Worker.UI(){
                public boolean compare(String text){return text.equals(args[1]);}
                public void code(String code){System.out.println(code);}
                int pass;
                public void progress(int n){
                    pass=n;
                    if(n==2 && args[0].equals("disconnect"))try{s.close();}catch(IOException ignored){}
                }
                public long available(){
                    try{
                        for(String line:java.nio.file.Files.readAllLines(java.nio.file.Paths.get("/proc/meminfo")))
                            if(line.startsWith("MemAvailable:")) return Long.parseLong(line.substring(13).trim().split(" +")[0])*1024;
                    }catch(IOException e){throw new AssertionError(e);}
                    throw new AssertionError();
                }
                public void guard() throws IOException {if(args[0].equals("unsafe") || (pass==2 && args[0].equals("pressure")))throw new IOException();}
            });
            System.out.println(msg);
        }
    }
}
