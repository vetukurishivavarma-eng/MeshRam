package dev.meshram.lan;

import java.io.*;
import java.net.*;
import java.security.*;
import java.security.cert.*;
import java.util.Locale;
import javax.net.ssl.*;

final class Worker {
    interface UI {
        boolean compare(String fingerprint);
        void code(String digits);
        long available();
        void progress(int pass);
        void guard() throws IOException;
    }
    static boolean local(byte[] a, byte[] b, int prefix) {
        if(a.length!=4 || b.length!=4 || prefix<1 || prefix>30) return false;
        int first=a[0]&255, second=a[1]&255;
        if(!(first==10 || first==172 && second>=16 && second<=31 || first==192 && second==168)) return false;
        for(int i=0;i<Math.max(24,prefix);i++)
            if(((a[i/8]^b[i/8]) & (128>>(i%8)))!=0) return false;
        int mask=255>>>(Math.max(24,prefix)-24),host=a[3]&mask;
        return host!=0 && host!=mask && a[3]!=b[3];
    }
    static final int M=1<<20;
    static class Pressure extends IOException { private static final long serialVersionUID=1; }
    static long heap(){
        Runtime r=Runtime.getRuntime();
        return r.totalMemory()-r.freeMemory();
    }
    static void budget(int size,int made) throws Pressure {
        long max=Runtime.getRuntime().maxMemory();
        if(size>max/(4*M) || max-heap()<(size-made)*1L*M+Math.max(32L*M,max/4))throw new Pressure();
    }
    static int[] logits(byte[] x){
        int[] scores=new int[10];
        for(int i=0;i<10;i++){
            scores[i]=100*Digits.W[8*i+7];
            for(int j=0;j<7;j++) scores[i]+=Digits.W[8*i+j]*(x[j]&255);
        }
        return scores;
    }
    static String test(SSLSocket tls,DataInputStream in,DataOutputStream out,int size,UI ui) throws Exception {
        byte[] seed=new byte[16];
        in.readFully(seed);
        tls.setSoTimeout(5000);
        ui.guard();
        budget(size,0);
        long initial=heap(),free=ui.available();
        final int chunk=M/4;
        byte[][] blocks=new byte[size*4][];
        long total=0;
        int bytes=0;
        java.util.Timer timeout=new java.util.Timer(true);
        timeout.schedule(new java.util.TimerTask(){
            public void run(){try{tls.close();}catch(IOException ignored){}}
        },20000);
        try {
            // Public reproducible synthetic weights. This seed is unrelated to TLS.
            javax.crypto.Cipher stream=javax.crypto.Cipher.getInstance("AES/CTR/NoPadding");
            stream.init(javax.crypto.Cipher.ENCRYPT_MODE,new javax.crypto.spec.SecretKeySpec(seed,"AES"),
                        new javax.crypto.spec.IvParameterSpec(new byte[16]));
            byte[] zeros=new byte[16384];
            for(int i=0;i<blocks.length;i++){
                if(tls.isClosed())throw new IOException();
                if(i%4==0)ui.guard();
                budget(size,i/4);
                blocks[i]=new byte[chunk];
                for(int k=0;k<chunk;k+=zeros.length)
                    if(stream.update(zeros,0,zeros.length,blocks[i],k)!=zeros.length) throw new IOException();
                bytes+=blocks[i].length;
            }
            ui.guard();
            budget(size,size);
            out.writeInt(bytes); out.writeLong(initial); out.writeLong(free); out.flush();
            for(int pass=1;pass<=3;pass++){
                byte[] x=new byte[23];
                in.readFully(x);
                for(int i=0;i<x.length;i++) if(x[i]<0 || x[i]>(i<16?8:100)) throw new IOException();
                ui.progress(pass);
                int retained=0;
                int[] result=new int[size*256];
                long start=System.nanoTime();
                for(int i=0;i<blocks.length;i++){
                    if(tls.isClosed())throw new IOException();
                    if(i%4==0)ui.guard();
                    budget(size,size);
                    byte[] weights=blocks[i];
                    retained+=weights.length;
                    for(int row=0;row<64;row++){
                        int y=0,offset=row*4096;
                        for(int tile=0;tile<16;tile++){
                            int sum=0;
                            for(int k=0;k<256;k++) sum+=(weights[offset++]&255)-128;
                            y+=x[tile]*sum;
                        }
                        result[i*64+row]=Math.max(0,y);
                    }
                }
                int[] scores=logits(java.util.Arrays.copyOfRange(x,16,23));
                long elapsed=System.nanoTime()-start;
                total+=elapsed;
                ui.guard();
                java.nio.ByteBuffer buf=java.nio.ByteBuffer.allocate(68+result.length*4);
                buf.putLong(elapsed).putLong(heap()).putLong(ui.available()).putInt(retained);
                for(int y:result)buf.putInt(y);
                for(int v:scores)buf.putInt(v);
                out.write(buf.array());out.flush();
            }
        } finally {
            java.util.Arrays.fill(blocks,null);
            timeout.cancel();
        }
        tls.setSoTimeout(15000);
        if(in.readUnsignedByte()!=1)throw new IOException();
        return String.format(Locale.US,"Laptop verified 3 passes · %d MiB reused%n%.2f ms phone total%nWeights released · run laptop again for a new session",size,total/1e6);
    }
    static String run(Socket socket, InetAddress host, int size, UI ui) throws Exception {
        if(size<4 || size>64 || Integer.bitCount(size)!=1)throw new IOException();
        budget(size,0);
        socket.connect(new InetSocketAddress(host,48571),5000);
        socket.setSoTimeout(45000);
        SSLContext ctx=SSLContext.getInstance("TLSv1.3");
        ctx.init(null,new TrustManager[]{new X509TrustManager(){
            public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
            public void checkClientTrusted(X509Certificate[] c,String type) throws CertificateException {throw new CertificateException();}
            public void checkServerTrusted(X509Certificate[] c,String type) throws CertificateException {
                try{
                    if(c.length!=1) throw new CertificateException();
                    c[0].checkValidity();
                    c[0].verify(c[0].getPublicKey());
                    StringBuilder text=new StringBuilder();
                    for(byte v:MessageDigest.getInstance("SHA-256").digest(c[0].getEncoded()))
                        text.append(String.format(Locale.US,"%02X",v&255));
                    if(!ui.compare(text.toString())) throw new CertificateException();
                }catch(GeneralSecurityException e){throw new CertificateException(e);}
            }
        }},null);
        try(SSLSocket tls=(SSLSocket)ctx.getSocketFactory().createSocket(socket,host.getHostAddress(),48571,true)){
            tls.setEnabledProtocols(new String[]{"TLSv1.3"});
            tls.setSoTimeout(45000);
            tls.startHandshake();
            ui.guard();
            String code=String.format(Locale.US,"%06d",new SecureRandom().nextInt(1000000));
            DataOutputStream out=new DataOutputStream(tls.getOutputStream());
            DataInputStream in=new DataInputStream(tls.getInputStream());
            out.writeByte(size);
            out.writeBytes(code);
            out.flush();
            ui.code(code);
            return test(tls,in,out,size,ui);
        }
    }
}
