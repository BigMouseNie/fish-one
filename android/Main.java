package cn.fishone.privatechat;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.content.Intent;
import android.provider.Settings;

import android.webkit.*;
import java.io.*;
import java.util.Collections;

public final class Main extends Activity {
    private static final String ORIGIN = "__CHAT_ORIGIN__";
    private static final String SECOND=ORIGIN.substring(0,ORIGIN.length()-4)+"two/";
    private WebView web;


    private static final String CHANNEL="current_room", STATUS="room_connection";
    private static final int NOTICE=17, CONNECTION=18;
    private NotificationManager notifications;
    private static Watch current;
    private static Inbox running;
    private static boolean background=true;
    private static boolean requested;

    // Never put login data in notifications or intents.
    static final class Watch {
        final String room, session, uid;
        long after;
        Watch(String room,String session,String uid,long after) {
            this.room=room; this.session=session; this.uid=uid; this.after=after;
        }
    }

    private void leaveRoom(){
        new InboxState(this).clear();
        current=null;
        requested=false;
        if(running!=null) running.pause();
        stopService(new Intent(this,Inbox.class));
        notifications.cancel(NOTICE);
    }
    private void enable(){
        if(current==null || background || isDestroyed() || requested ||
                !notifications.areNotificationsEnabled() ||
                notifications.getNotificationChannel(CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE) return;
        try {
            startForegroundService(new Intent(this,Inbox.class));
            requested=true;
        } catch (IllegalStateException | SecurityException ignored) {
            android.widget.Toast.makeText(this,"后台提醒未启动，请检查系统后台权限",0).show();
        }
    }
    public final class RoomAlerts {
        @JavascriptInterface public void settings(){runOnUiThread(()->{
            Intent i=new Intent(notifications.areNotificationsEnabled()?
                    Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS:Settings.ACTION_APP_NOTIFICATION_SETTINGS);
            i.putExtra(Settings.EXTRA_APP_PACKAGE,getPackageName()).putExtra(Settings.EXTRA_CHANNEL_ID,CHANNEL);
            try{startActivity(i);}catch(android.content.ActivityNotFoundException e){
                startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,android.net.Uri.parse("package:"+getPackageName())));
            }
        });}
        @JavascriptInterface public void leave(){ runOnUiThread(Main.this::leaveRoom); }
        @JavascriptInterface public void ready(String room,String session,String uid,long after) {
            runOnUiThread(()->{
                if(isDestroyed() || background || (!"one".equals(room) && !"two".equals(room)) || session==null || uid==null || after<0) return;
                if(current==null || !current.room.equals(room) || !current.session.equals(session)){
                    leaveRoom();
                    current=new Watch(room,session,uid,after);
                } else if(after>current.after){
                    current.after=after;
                    if(running!=null)new InboxState(Main.this).advance(after);
                }
                if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != PackageManager.PERMISSION_GRANTED) {
                    if(!getPreferences(MODE_PRIVATE).getBoolean("askedNotifications",false)){
                        getPreferences(MODE_PRIVATE).edit().putBoolean("askedNotifications",true).apply();
                        requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS},63);
                    }
                    return;
                }
                enable();
            });
        }
    }
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){
        super.onRequestPermissionsResult(code,permissions,results);
        if(code==63) enable();
    }
    @Override protected void onResume(){
        super.onResume();
        background=false;
        if(running!=null) running.pause();
        notifications.cancel(NOTICE);
        enable();
        web.evaluateJavascript("window.roomVisibility?.(true)",null);
    }
    @Override protected void onStop(){
        background=true;
        web.evaluateJavascript("window.roomVisibility?.(false)",null);
        if(running!=null) running.listen();
        super.onStop();
    }

    @Override protected void onNewIntent(Intent intent){
        super.onNewIntent(intent);
        if("openChat".equals(intent.getAction()))
            web.evaluateJavascript("window.openFishChat?.()",null);
    }

    public static final class Inbox extends android.app.Service {
        private final android.os.Handler ui=new android.os.Handler(android.os.Looper.getMainLooper());
        private volatile Thread worker;
        private volatile java.net.HttpURLConnection activeRequest;
        private int unread;
        private PendingIntent tap;
        @Override public android.os.IBinder onBind(Intent i){return null;}
        @Override public int onStartCommand(Intent intent,int flags,int startId){
            running=this;
            tap=PendingIntent.getActivity(this,NOTICE,new Intent(this,Main.class).setAction("openChat")
                    .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            startForeground(CONNECTION,new Notification.Builder(this,STATUS)
                    .setSmallIcon(android.R.drawable.stat_notify_chat).setContentTitle("大肥鱼")
                    .setContentText("正在后台接收消息").setContentIntent(tap)
                    .setOngoing(true).setShowWhen(false).build());
            InboxState state=new InboxState(this);
            if(intent==null && current==null)current=state.restore();
            NotificationManager manager=getSystemService(NotificationManager.class);
            if(current==null || !manager.areNotificationsEnabled() ||
                    manager.getNotificationChannel(CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE){
                state.clear();
                stopSelf();
                return START_NOT_STICKY;
            }
            requested=true;
            if(intent!=null)state.save(current);
            if(background)listen();
            return START_STICKY;
        }
        @Override public void onTaskRemoved(Intent task){
            background=true;
            listen();
        }
        @Override public void onDestroy(){
            pause();
            if(running==this){running=null;requested=false;}
            super.onDestroy();
        }
        synchronized void pause(){
            Thread old=worker;
            worker=null;
            unread=0;
            if(old!=null){
                old.interrupt();
                java.net.HttpURLConnection active=activeRequest;
                if(active!=null) new Thread(active::disconnect,"room-close").start();
            }
        }
        void listen(){
            if(current==null || worker!=null) return;
            Watch watch=current;
            long cursor=watch.after;
            worker=new Thread(()->receive(watch,cursor),"room-inbox");
            worker.start();
        }
        private void receive(Watch w,long cursor){
            Thread owner=Thread.currentThread();
            int delay=2;
            while(worker==owner){
                java.net.HttpURLConnection conn=null;
                try{
                    conn=(java.net.HttpURLConnection)new java.net.URL(("two".equals(w.room)?SECOND:ORIGIN)+"messages?After="+cursor+"&Wait=1").openConnection();
                    conn.setInstanceFollowRedirects(false);
                    conn.setUseCaches(false);
                    conn.setConnectTimeout(8000);
                    conn.setReadTimeout(26000);

                    conn.setRequestProperty("X-Session",w.session);
                    conn.setRequestProperty("After",Long.toString(cursor));
                    conn.setRequestProperty("Wait","1");
                    synchronized(this){
                        if(worker!=owner) return;
                        activeRequest=conn;
                    }
                    int status=conn.getResponseCode();
                    if(status==401 || status==403){
                        ui.post(()->{if(worker==owner){current=null;new InboxState(this).clear();getSystemService(NotificationManager.class).cancel(NOTICE);stopSelf();}});
                        return;
                    }
                    if(status!=200) throw new IOException();
                    ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                    try(InputStream in=conn.getInputStream()){
                        byte[] buf=new byte[8192];
                        int n;
                        while((n=in.read(buf))!=-1){
                            if(worker!=owner) return;
                            bytes.write(buf,0,n);
                            if(bytes.size()>2097152) throw new IOException();
                        }
                    }
                    org.json.JSONObject page=new org.json.JSONObject(bytes.toString("UTF-8"));
                    org.json.JSONArray rows=page.getJSONArray("rows");
                    int count=0;
                    String preview="";
                    for(int i=0;i<rows.length();i++){
                        org.json.JSONArray row=rows.getJSONArray(i);
                        long seq=row.getLong(0);
                        if(seq<=cursor) continue;
                        cursor=seq;
                        String sender=row.getString(1);
                        if(w.uid.equals(sender)) continue;
                        count++;
                        String body="sticker".equals(row.optString(5))?"[表情]":row.getString(3);
                        preview=body.substring(0,Math.min(160,body.length()));
                    }
                    final int added=count;
                    final String text=preview;
                    final long end=cursor;
                    if(rows.length()>0) ui.post(()->{
                        if(worker!=owner || !background || current!=w) return;
                        w.after=end;
                        new InboxState(this).advance(end);
                        if(added>0) notifyRoom(text,added);
                    });
                    delay=2;
                }catch(IOException | org.json.JSONException | RuntimeException ex){
                    try{Thread.sleep(delay*1000L);}catch(InterruptedException stop){return;}
                    delay=Math.min(delay*2,30);
                }finally{
                    synchronized(this){if(activeRequest==conn) activeRequest=null;}
                    if(conn!=null) conn.disconnect();
                }
            }
        }
        private void notifyRoom(String text,int count){
            unread+=count;
            Notification notice=new Notification.Builder(this,CHANNEL)
                    .setSmallIcon(android.R.drawable.stat_notify_chat)
                    .setLargeIcon(android.graphics.drawable.Icon.createWithResource(this,getApplicationInfo().icon))
                    .setContentTitle("大肥鱼"+(unread>1?" · "+unread+" 条新消息":""))
                    .setStyle(new Notification.BigTextStyle().bigText(text))
                    .setContentText(text).setNumber(unread).setContentIntent(tap).setAutoCancel(true)
                    .setCategory(Notification.CATEGORY_MESSAGE)
                    .setVisibility(Notification.VISIBILITY_PRIVATE).build();
            try{getSystemService(NotificationManager.class).notify(NOTICE,notice);}catch(SecurityException ignored){}
        }
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(0xffedf5ff);
        getWindow().setNavigationBarColor(0xfff9fbff);
        getWindow().getDecorView().setSystemUiVisibility(0x2000 | 0x10);
        web = new WebView(this);
        setContentView(web);
        WebSettings cfg=web.getSettings();
        cfg.setJavaScriptEnabled(true);
        cfg.setDomStorageEnabled(true);
        cfg.setAllowFileAccess(false);
        cfg.setAllowContentAccess(false);
        cfg.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebChromeClient(new android.webkit.WebChromeClient());
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req) {
                String url=req.getUrl().toString();
                return req.isForMainFrame()? !ORIGIN.equals(url):
                    !(url.equals(ORIGIN+"views/tide/index.html") || url.equals(ORIGIN+"views/recall/index.html"));
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest req){
                String url=req.getUrl().toString();

                if (req.isForMainFrame() && ORIGIN.equals(url)) {
                    try {
                        return new WebResourceResponse("text/html","UTF-8",200,"OK",
                            Collections.singletonMap("Cache-Control","no-store"),getAssets().open("room.html"));
                    } catch(IOException ignored) {}
                } else if (!req.isForMainFrame() && url.startsWith(SECOND) && !url.startsWith(SECOND+"views/")) {
                    return null;
                } else if (!req.isForMainFrame() && url.startsWith(ORIGIN)) {
                    if(!url.startsWith(ORIGIN+"views/")) return null;
                    String path=req.getUrl().getPath().substring(5);
                    if(path.matches("views/(tide/|recall/)?[a-zA-Z0-9_-]+[.](js|html|css|webp|svg)")){
                        String type=path.endsWith(".js")?"text/javascript":path.endsWith(".css")?"text/css":
                            path.endsWith(".html")?"text/html":path.endsWith(".webp")?"image/webp":"image/svg+xml";
                        try{return new WebResourceResponse(type,type.startsWith("image")?null:"UTF-8",getAssets().open(path));}
                        catch(IOException ignored){}
                    }
                }
                return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",null,new ByteArrayInputStream(new byte[0]));
            }
        });
        notifications=getSystemService(NotificationManager.class);
        NotificationChannel messages=new NotificationChannel(CHANNEL,"大肥鱼的新消息",NotificationManager.IMPORTANCE_HIGH);
        messages.setDescription("收到私聊时显示消息横幅");
        messages.enableVibration(true);
        notifications.createNotificationChannel(messages);
        notifications.createNotificationChannel(new NotificationChannel(STATUS,"后台接收状态",NotificationManager.IMPORTANCE_LOW));
        web.addJavascriptInterface(new RoomAlerts(),"FishAlerts");
        web.loadUrl(ORIGIN);
    }
    @Override public void onBackPressed() {
        if(web==null){super.onBackPressed();return;}
        web.evaluateJavascript("window.closeSheet?.()",value->{if(!"true".equals(value))moveTaskToBack(true);});
    }
    @Override public void onDestroy(){
        // Closing the activity must not tear down the message service.

        if(web!=null) web.destroy();
        super.onDestroy();
    }
}
