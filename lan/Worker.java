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
        void boundary() throws IOException;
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
    static String test(SSLSocket tls,DataInputStream in,DataOutputStream out,File file,UI ui) throws Exception {
        if(in.readUnsignedByte()!=4)throw new IOException();
        tls.setSoTimeout(15000);
        ui.guard();
        Story model=new Story(file,()->{if(tls.isClosed()) throw new IOException();});
        ui.guard();
        out.writeByte(4);out.flush();
        float[] x=new float[Story.N];
        byte[] packet=new byte[Story.N*4];
        java.nio.FloatBuffer floats=java.nio.ByteBuffer.wrap(packet).order(java.nio.ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        long total=0;
        for(int step=0;step<Story.T;step++){
            in.readFully(packet);
            floats.rewind();floats.get(x);
            for(float f:x)if(!Float.isFinite(f)||Math.abs(f)>100000)throw new IOException();
            ui.boundary();
            ui.progress(step+1);
            long start=System.nanoTime();
            model.forward(x,ui::guard);
            long elapsed=System.nanoTime()-start;
            total+=elapsed;
            floats.rewind();floats.put(x);
            out.writeLong(elapsed);out.writeLong(heap());out.writeLong(ui.available());
            out.write(packet);out.flush();
        }
        if(in.readUnsignedByte()!=1)throw new IOException();
        return String.format(Locale.US,"Laptop verified all 16 tokens%nPhone total %.2f s · session ended",total/1e9);
    }
    static String run(Socket socket, InetAddress host, File file, UI ui) throws Exception {
        ui.guard();
        socket.connect(new InetSocketAddress(host,48572),5000);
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
        try(SSLSocket tls=(SSLSocket)ctx.getSocketFactory().createSocket(socket,host.getHostAddress(),48572,true)){
            tls.setEnabledProtocols(new String[]{"TLSv1.3"});
            tls.setSoTimeout(45000);
            tls.startHandshake();
            ui.guard();
            String code=String.format(Locale.US,"%06d",new SecureRandom().nextInt(1000000));
            DataOutputStream out=new DataOutputStream(tls.getOutputStream());
            DataInputStream in=new DataInputStream(tls.getInputStream());
            out.writeByte(4);
            out.writeBytes(code);
            out.flush();
            ui.code(code);
            return test(tls,in,out,file,ui);
        }
    }
}
