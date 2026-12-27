package dev.meshram.lan;
import java.io.*;
import java.net.*;
public class Probe {
    public static void main(String[] args)throws Exception{
        try(Socket sock=new Socket()){
            String msg=Worker.run(sock,InetAddress.getByName("127.0.0.1"),new File(args[2]),new Worker.UI(){
                int step;
                public boolean compare(String id){return id.equals(args[1]);}
                public void code(String digits){System.out.println(digits);}
                public void progress(int n){step=n;}
                public long available(){
                    try{
                        for(String line:java.nio.file.Files.readAllLines(java.nio.file.Paths.get("/proc/meminfo")))
                            if(line.startsWith("MemAvailable:"))return Long.parseLong(line.substring(13).trim().split(" +")[0])*1024;
                    }catch(IOException e){throw new AssertionError(e);}
                    throw new AssertionError();
                }
                public void guard()throws IOException{
                    if(step==6 && args[0].equals("pressure"))throw new IOException();
                }
                public void boundary()throws IOException{
                    if(step==7 && args[0].equals("drop"))sock.close();
                    if(step==8 && args[0].equals("pause")){
                        try{Thread.sleep(400);}catch(InterruptedException e){throw new IOException();}
                    }
                }
            });
            System.out.println(msg);
        }
    }
}
