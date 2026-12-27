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
    static byte[] compute(byte[] x,boolean digit) {
        if(digit) {
            int label=0, best=Integer.MIN_VALUE;
            for(int i=0;i<10;i++){
                int s=100*Digits.W[8*i+7];
                for(int j=0;j<7;j++) s+=Digits.W[8*i+j]*(x[j]&255);
                if(s>best){ best=s; label=i; }
            }
            return new byte[]{(byte)label};
        }
        byte[] out=new byte[2048];
        for(int i=0;i<32;i++) for(int j=0;j<32;j++){
            int sum=0;
            for(int k=0;k<32;k++) sum+=x[32*i+k]*x[1024+32*k+j];
            out[64*i+2*j]=(byte)(sum>>8);
            out[64*i+2*j+1]=(byte)sum;
        }
        return out;
    }
    static String run(Socket socket, InetAddress host, boolean digit, UI ui) throws Exception {
        socket.connect(new InetSocketAddress(host,48570),5000);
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
        try(SSLSocket tls=(SSLSocket)ctx.getSocketFactory().createSocket(socket,host.getHostAddress(),48570,true)){
            tls.setEnabledProtocols(new String[]{"TLSv1.3"});
            tls.setSoTimeout(45000);
            tls.startHandshake();
            ui.guard();
            String code=String.format(Locale.US,"%06d",new SecureRandom().nextInt(1000000));
            DataOutputStream out=new DataOutputStream(tls.getOutputStream());
            DataInputStream in=new DataInputStream(tls.getInputStream());
            out.writeByte(digit?2:1);
            out.writeBytes(code);
            out.flush();
            ui.code(code);
            byte[] x=new byte[digit?7:2048];
            in.readFully(x);
            for(byte v:x) if(v<0 || v>(digit?100:9)) throw new IOException();
            ui.guard();
            long start=System.nanoTime();
            byte[] result=compute(x,digit);
            long elapsed=System.nanoTime()-start;
            ui.guard();
            tls.setSoTimeout(8000);
            out.writeLong(elapsed);
            out.write(result);
            out.flush();
            if(in.readUnsignedByte()!=1) throw new IOException();
            return String.format(Locale.US,"Laptop verified %s\nPhone compute %.4f ms\n%d bytes sent · %d received\nSession closed",digit?"digit "+result[0]:"1,024 cells",elapsed/1e6,15+result.length,1+x.length);
        }
    }
}
