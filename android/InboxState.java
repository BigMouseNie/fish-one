package cn.fishone.privatechat;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

// Recovery after Android restarts the service without a WebView.
// Never persist message bodies or put login data in service intents.
final class InboxState {
    private final SharedPreferences prefs;
    InboxState(Context context){
        prefs=context.getSharedPreferences("inbox",Context.MODE_PRIVATE);
    }
    private SecretKey key(boolean create) throws Exception {
        String alias="fishone.inbox.v1";
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if(store.containsAlias(alias))return (SecretKey)store.getKey(alias,null);
        if(!create)throw new java.io.IOException();
        KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }
    void clear(){prefs.edit().clear().apply();}
    void advance(long after){prefs.edit().putLong("after",after).apply();}
    void save(Main.Watch watch){
        try{
            Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE,key(true));
            byte[] sealed=cipher.doFinal((watch.room+"\n"+watch.session).getBytes("UTF-8"));
            prefs.edit().putString("iv",Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP))
                    .putString("sealed",Base64.encodeToString(sealed,Base64.NO_WRAP))
                    .putLong("after",watch.after).apply();
        }catch(Exception unavailable){clear();}
    }
    Main.Watch restore(){
        if(!prefs.contains("sealed"))return null;
        try{
            Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
            byte[] iv=Base64.decode(prefs.getString("iv",""),Base64.NO_WRAP);
            cipher.init(Cipher.DECRYPT_MODE,key(false),new GCMParameterSpec(128,iv));
            byte[] plain=cipher.doFinal(Base64.decode(prefs.getString("sealed",""),Base64.NO_WRAP));
            String[] login=new String(plain,"UTF-8").split("\n",2);
            return new Main.Watch(login[0],login[1],"owner",prefs.getLong("after",0));
        }catch(Exception unavailable){clear();return null;}
    }
}
