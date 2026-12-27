package dev.meshram.lan;

import java.io.*;
import java.nio.*;
import java.nio.channels.FileChannel;
import java.security.MessageDigest;
import java.util.Locale;

/** SmolLM2-135M layers 10..29. One fixed sequence, no external operators. */
final class Story {
    static final int LENGTH=141615364, DATA=141603840, N=576, D=64, T=20;
    static final String SHA="e460054a0cdd6993f132b1b37abf33a3ba7130c16e9547d092904a28944a699f";
    interface Check {void check() throws IOException;}
    static void verify(InputStream in,OutputStream dest,Check check)throws Exception {
        MessageDigest sha=MessageDigest.getInstance("SHA-256");
        byte[] buf=new byte[65536];
        int total=0;
        for(int n;(n=in.read(buf))!=-1;){
            if(n==0 || (total+=n)>LENGTH)throw new IOException();
            check.check();
            sha.update(buf,0,n);
            if(dest!=null)dest.write(buf,0,n);
        }
        StringBuilder hex=new StringBuilder();
        for(byte v:sha.digest())hex.append(String.format(Locale.ROOT,"%02x",v&255));
        if(total!=LENGTH || !SHA.equals(hex.toString()))throw new IOException("Incorrect phone shard");
    }
    final ShortBuffer weights;
    final short[] row=new short[16384];
    final float[] keys=new float[20*T*192], values=new float[keys.length];
    final float[] q=new float[N], y=new float[N], k=new float[192], v=new float[192];
    final float[] att=new float[N], tmp=new float[N], gate=new float[1536], up=new float[1536];
    final float[] scores=new float[T], cos=new float[32], sin=new float[32];
    int pos;

    Story(File file,Check check)throws Exception {
        if(file.length()!=LENGTH)throw new IOException();
        try(FileInputStream f=new FileInputStream(file)){
            verify(f,null,check);
            weights=f.getChannel().map(FileChannel.MapMode.READ_ONLY,0,DATA)
                    .order(ByteOrder.LITTLE_ENDIAN).asShortBuffer();
        }
    }
    void norm(float[] x){
        double sum=0;
        for(float f:x)sum+=f*f;
        float scale=(float)(1/Math.sqrt(sum/N+1e-5));
        weights.get(row,0,N);
        for(int i=0;i<N;i++) y[i]=x[i]*scale*Float.intBitsToFloat(row[i]<<16);
    }
    void mul(float[] x,float[] out){
        final int width=x.length,rows=row.length/width;
        for(int first=0;first<out.length;first+=rows){
            int count=Math.min(rows,out.length-first);
            weights.get(row,0,width*count);
            int at=0;
            for(int j=0;j<count;j++){
                float a=0,b=0,c=0,d=0;
                for(int i=0;i<width;i+=4){
                    a+=x[i]*Float.intBitsToFloat(row[at++]<<16);
                    b+=x[i+1]*Float.intBitsToFloat(row[at++]<<16);
                    c+=x[i+2]*Float.intBitsToFloat(row[at++]<<16);
                    d+=x[i+3]*Float.intBitsToFloat(row[at++]<<16);
                }
                out[first+j]=(a+b)+(c+d);
            }
        }
    }
    void rotate(float[] x){
        for(int h=0;h<x.length;h+=D)for(int j=0;j<32;j++){
            float a=x[h+j],b=x[h+j+32];
            x[h+j]=a*cos[j]-b*sin[j];
            x[h+j+32]=b*cos[j]+a*sin[j];
        }
    }
    void attention(int layer){
        rotate(q);rotate(k);
        int base=layer*T*192;
        System.arraycopy(k,0,keys,base+pos*192,192);
        System.arraycopy(v,0,values,base+pos*192,192);
        for(int h=0;h<9;h++){
            int head=h*D,kv=base+(h/3)*D;
            float max=-Float.MAX_VALUE;
            for(int t=0;t<=pos;t++){
                float dot=0;
                for(int j=0;j<D;j++)dot+=q[head+j]*keys[kv+t*192+j];
                scores[t]=dot/8;
                max=Math.max(max,scores[t]);
            }
            float sum=0;
            for(int t=0;t<=pos;t++)sum+=scores[t]=(float)Math.exp(scores[t]-max);
            for(int j=0;j<D;j++){
                float val=0;
                for(int t=0;t<=pos;t++)val+=scores[t]*values[kv+t*192+j];
                att[head+j]=val/sum;
            }
        }
    }
    void forward(float[] x,Check guard)throws IOException {
        if(pos>=T || x.length!=N)throw new IOException();
        for(int j=0;j<32;j++){
            double f=pos*Math.pow(100000,-j/32.0);
            cos[j]=(float)Math.cos(f);sin[j]=(float)Math.sin(f);
        }
        weights.rewind();
        for(int layer=0;layer<20;layer++){
            if(layer%4==0)guard.check();
            norm(x);mul(y,q);mul(y,k);mul(y,v);
            attention(layer);mul(att,tmp);
            for(int j=0;j<N;j++)x[j]+=tmp[j];
            norm(x);mul(y,gate);mul(y,up);
            for(int j=0;j<gate.length;j++)gate[j]=(float)(gate[j]/(1+Math.exp(-gate[j])))*up[j];
            mul(gate,tmp);
            for(int j=0;j<N;j++) x[j]+=tmp[j];
        }
        if(weights.hasRemaining())throw new IOException();
        for(float f:x)if(!Float.isFinite(f))throw new IOException();
        pos++;
    }
}
