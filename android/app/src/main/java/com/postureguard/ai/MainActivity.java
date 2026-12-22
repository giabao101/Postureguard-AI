package com.postureguard.ai;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.text.TextUtils;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * PostureGuard AI: mở trang web toàn màn hình trong WebView riêng của app (không chạy trong Chrome).
 * Web đổi thì app tự đổi theo. App nối thêm những thứ WebView không tự có:
 *  - quyền camera + micro cho camera AI và hỏi bằng giọng nói,
 *  - giọng đọc nhắc tư thế (WebView không có speechSynthesis → dùng TextToSpeech của Android, cầu nối "PGTts"),
 *  - lưu file: Excel (tải qua DownloadManager, kèm cookie đăng nhập) và ảnh tạo trong trang (blob, cầu nối "PGApp"),
 *  - chọn ảnh gửi trợ lý AI.
 * Phần JavaScript dùng hai cầu nối này nằm trong trang web (dashboard_html.py, khối "ỨNG DỤNG ANDROID").
 */
public class MainActivity extends Activity {

    private static final int REQ_MEDIA = 1;
    private static final int REQ_FILE = 2;
    private static final int BG = Color.parseColor("#040C18");
    private static long lastCrashAt;                  // lần gần nhất bộ hiển thị web bị Android tắt

    private WebView web;
    private TextView loading;
    private String startUrl;
    private String host;

    private PermissionRequest pendingPermission;
    private ValueCallback<Uri[]> fileCallback;

    private TextToSpeech tts;
    private volatile boolean ttsReady;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        startUrl = getString(R.string.launchUrl);
        host = Uri.parse(startUrl).getHost();

        web = new WebView(this);
        web.setBackgroundColor(BG);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);   // video camera chia sẻ + tiếng nhắc tự phát
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);                    // ảnh chọn từ thư viện (content://)
        s.setSupportMultipleWindows(false);
        s.setUserAgentString(s.getUserAgentString() + " PostureGuardApp/" + BuildConfigVersion.name(this));

        CookieManager.getInstance().setAcceptCookie(true);

        web.addJavascriptInterface(new AppBridge(), "PGApp");
        web.addJavascriptInterface(new TtsBridge(), "PGTts");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener(this::download);

        loading = new TextView(this);
        loading.setText(R.string.loading);
        loading.setTextColor(Color.WHITE);
        loading.setTextSize(15);
        loading.setGravity(Gravity.CENTER_HORIZONTAL | Gravity.BOTTOM);
        loading.setPadding(32, 0, 32, (int) (96 * getResources().getDisplayMetrics().density));
        loading.setBackgroundResource(R.drawable.launch_bg);

        FrameLayout root = new FrameLayout(this);
        root.addView(web);
        root.addView(loading);
        setContentView(root);

        tts = new TextToSpeech(this, status -> {
            ttsReady = status == TextToSpeech.SUCCESS;
            if (ttsReady) js("window.__pgTtsVoices&&__pgTtsVoices()");
        });
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
            @Override public void onStart(String id) { ttsEvent(id, "start"); }
            @Override public void onDone(String id) { ttsEvent(id, "end"); }
            @Override public void onError(String id) { ttsEvent(id, "error"); }
            @Override public void onStop(String id, boolean interrupted) { ttsEvent(id, "canceled"); }
        });

        Uri link = getIntent() != null ? getIntent().getData() : null;
        web.loadUrl(isOurs(link) ? link.toString() : startUrl);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        Uri link = intent.getData();
        if (isOurs(link)) web.loadUrl(link.toString());   // mở link mã liên kết / QR ngay trong app
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else moveTaskToBack(true);   // giữ phiên + camera nền như app thường, không đóng hẳn
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
    }

    @Override
    protected void onDestroy() {
        if (tts != null) tts.shutdown();
        ((FrameLayout) web.getParent()).removeView(web);
        web.destroy();
        super.onDestroy();
    }

    /** Ẩn màn hình chờ bằng hiệu ứng mờ dần, rồi bỏ ảnh logo ở nền cửa sổ (khỏi vẽ chồng mỗi khung hình). */
    private void hideLoading() {
        if (loading.getVisibility() != View.VISIBLE || loading.getAlpha() < 1f) return;
        loading.animate().alpha(0f).setDuration(220).withEndAction(() -> {
            loading.setVisibility(View.GONE);
            loading.setBackground(null);
            getWindow().setBackgroundDrawable(new ColorDrawable(BG));
        });
    }

    private boolean isOurs(Uri url) {
        return url != null && "https".equals(url.getScheme()) && TextUtils.equals(url.getHost(), host);
    }

    private void js(String code) {
        runOnUiThread(() -> { if (web != null) web.evaluateJavascript(code, null); });
    }

    private void toast(String text) {
        runOnUiThread(() -> Toast.makeText(MainActivity.this, text, Toast.LENGTH_LONG).show());
    }

    // ── Trang ─────────────────────────────────────────────────────────────────────────────────
    private final class Client extends WebViewClient {
        // Chỉ trang PostureGuard mở trong app; liên kết khác (DeepTutor, tài liệu…) mở bằng trình duyệt.
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (isOurs(url)) return false;
            if ("blob".equals(url.getScheme()) || "data".equals(url.getScheme())) return true;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, url));
            } catch (ActivityNotFoundException e) {
                // Không có ứng dụng nào mở được liên kết này: bỏ qua.
            }
            return true;
        }

        @Override
        public void onPageCommitVisible(WebView view, String url) {
            hideLoading();
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) showWaiting(view);
        }

        // Máy chủ đang khởi động lại (vd vừa cập nhật web) → trang chờ thay cho trang lỗi trắng.
        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            int code = response.getStatusCode();
            if (request.isForMainFrame() && code >= 502 && code <= 504) showWaiting(view);
        }

        // Máy thiếu RAM: Android tắt bộ hiển thị web. Không xử lý thì cả app văng → mở lại trang.
        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            long now = SystemClock.elapsedRealtime();
            boolean again = lastCrashAt != 0 && now - lastCrashAt < 15_000;
            lastCrashAt = now;
            if (again) finish();          // vừa mở lại đã hỏng tiếp → dừng, tránh lặp vô hạn
            else recreate();
            return true;
        }

        /** Trang chờ: cứ 4 giây hỏi máy chủ, kết nối được là tự vào lại. */
        private void showWaiting(WebView view) {
            hideLoading();
            String html = "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                    + "<body style='margin:0;background:#040C18;color:#E4F2FF;font-family:sans-serif;text-align:center;padding:35vh 24px 0'>"
                    + "<h3>" + getString(R.string.offlineTitle) + "</h3><p style='opacity:.7'>" + getString(R.string.offlineHint) + "</p>"
                    + "<a style='display:inline-block;margin-top:14px;padding:13px 30px;border-radius:26px;"
                    + "background:linear-gradient(90deg,#00E5FF,#00FF9C);color:#04121F;font-weight:700;text-decoration:none' href='"
                    + startUrl + "'>" + getString(R.string.retry) + "</a>"
                    + "<script>setInterval(function(){fetch('/api/health',{cache:'no-store'}).then(function(r){"
                    + "if(r.ok)location.replace('" + startUrl + "')}).catch(function(){})},4000)</script>";
            view.loadDataWithBaseURL(startUrl, html, "text/html", "utf-8", null);
        }
    }

    // ── Camera / micro / chọn ảnh ─────────────────────────────────────────────────────────────
    private final class Chrome extends WebChromeClient {
        @Override
        public void onPermissionRequest(PermissionRequest request) {
            runOnUiThread(() -> {
                if (!isOurs(request.getOrigin())) { request.deny(); return; }
                List<String> missing = new ArrayList<>();
                for (String r : request.getResources()) {
                    String p = androidPermission(r);
                    if (p != null && checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED && !missing.contains(p)) missing.add(p);
                }
                if (missing.isEmpty()) { grantAllowed(request); return; }
                if (pendingPermission != null) pendingPermission.deny();
                pendingPermission = request;
                requestPermissions(missing.toArray(new String[0]), REQ_MEDIA);
            });
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = callback;
            try {
                startActivityForResult(params.createIntent(), REQ_FILE);
            } catch (ActivityNotFoundException e) {
                fileCallback = null;
                return false;
            }
            return true;
        }
    }

    private static String androidPermission(String webResource) {
        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(webResource)) return Manifest.permission.CAMERA;
        if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(webResource)) return Manifest.permission.RECORD_AUDIO;
        return null;
    }

    /** Chỉ cấp cho trang những tài nguyên mà Android đã cho phép. */
    private void grantAllowed(PermissionRequest request) {
        List<String> ok = new ArrayList<>();
        for (String r : request.getResources()) {
            String p = androidPermission(r);
            if (p != null && checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED) ok.add(r);
        }
        if (ok.isEmpty()) {
            request.deny();
            toast(getString(R.string.permDenied));
        } else {
            request.grant(ok.toArray(new String[0]));
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == REQ_MEDIA && pendingPermission != null) {
            grantAllowed(pendingPermission);
            pendingPermission = null;
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == REQ_FILE && fileCallback != null) {
            fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileCallback = null;
        }
    }

    // ── Tải file từ máy chủ (Excel báo cáo): DownloadManager kèm cookie đăng nhập ───────────────
    private void download(String url, String userAgent, String disposition, String mime, long length) {
        Uri uri = Uri.parse(url);
        if (!isOurs(uri)) return;
        String name = URLUtil.guessFileName(url, disposition, mime);
        try {
            DownloadManager.Request r = new DownloadManager.Request(uri);
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null) r.addRequestHeader("Cookie", cookie);
            r.addRequestHeader("User-Agent", userAgent);
            r.setTitle(name);
            r.setMimeType(mime);
            r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            } else {
                r.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);
            }
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(r);
            toast(getString(R.string.downloading, name));
        } catch (RuntimeException e) {
            toast(getString(R.string.saveFailed));
        }
    }

    // ── Cầu nối "PGApp": lưu file tạo trong trang (ảnh kết quả phiên học…) ──────────────────────
    private final class AppBridge {
        @JavascriptInterface
        public String version() {
            return BuildConfigVersion.name(MainActivity.this);
        }

        @JavascriptInterface
        public void saveFile(String name, String mime, String base64) {
            String safe = (name == null ? "file" : name).replaceAll("[^A-Za-z0-9._-]", "_");
            String type = mime == null || mime.isEmpty() ? "application/octet-stream" : mime.split(";")[0];
            try {
                byte[] data = Base64.decode(base64, Base64.DEFAULT);
                try (OutputStream out = open(safe, type)) {
                    out.write(data);
                }
                toast(getString(R.string.saved, safe));
            } catch (IOException | RuntimeException e) {
                toast(getString(R.string.saveFailed));
            }
        }

        private OutputStream open(String name, String mime) throws IOException {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
                return new FileOutputStream(new File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), name));
            }
            ContentValues v = new ContentValues();
            v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            v.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
            Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
            OutputStream out = uri == null ? null : getContentResolver().openOutputStream(uri);
            if (out == null) throw new IOException("khong mo duoc file");
            return out;
        }
    }

    // ── Cầu nối "PGTts": giọng đọc Android cho lời nhắc tư thế + câu trả lời AI ──────────────────
    private void ttsEvent(String id, String event) {
        js("window.__pgTtsEv&&__pgTtsEv(" + JSONObject.quote(id) + "," + JSONObject.quote(event) + ")");
    }

    private final class TtsBridge {
        /** Danh sách giọng tiếng Việt + tiếng Anh: [{name, lang, local}]. */
        @JavascriptInterface
        public String voices() {
            JSONArray out = new JSONArray();
            if (!ttsReady) return out.toString();
            try {
                Set<Voice> all = tts.getVoices();
                Set<String> seen = new HashSet<>();
                if (all != null) {
                    for (Voice v : all) {
                        String lang = v.getLocale().toLanguageTag();
                        String l = lang.toLowerCase(Locale.ROOT);
                        if (!(l.startsWith("vi") || l.startsWith("en"))) continue;
                        if (v.getFeatures() != null && v.getFeatures().contains("notInstalled")) continue;
                        if (!seen.add(v.getName())) continue;
                        out.put(new JSONObject().put("name", v.getName()).put("lang", lang)
                                .put("local", !v.isNetworkConnectionRequired()));
                    }
                }
                if (out.length() == 0 && tts.isLanguageAvailable(new Locale("vi", "VN")) >= TextToSpeech.LANG_AVAILABLE) {
                    out.put(new JSONObject().put("name", "Android vi-VN").put("lang", "vi-VN").put("local", true));
                }
            } catch (Exception e) {
                // trả danh sách rỗng: trang tự dùng giọng mặc định
            }
            return out.toString();
        }

        @JavascriptInterface
        public void speak(String id, String text, String lang, String voiceName, float rate, float pitch, float volume) {
            if (!ttsReady || text == null) { ttsEvent(id, "error"); return; }
            synchronized (this) {
                Voice chosen = null;
                Set<Voice> all = tts.getVoices();
                if (voiceName != null && !voiceName.isEmpty() && all != null) {
                    for (Voice v : all) if (v.getName().equals(voiceName)) { chosen = v; break; }
                }
                if (chosen != null) tts.setVoice(chosen);
                else tts.setLanguage(lang == null || lang.isEmpty() ? new Locale("vi", "VN") : Locale.forLanguageTag(lang));
                tts.setSpeechRate(rate > 0 ? rate : 1f);
                tts.setPitch(pitch > 0 ? pitch : 1f);
                Bundle params = new Bundle();
                params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, Math.max(0f, Math.min(1f, volume)));
                if (tts.speak(text, TextToSpeech.QUEUE_ADD, params, id) != TextToSpeech.SUCCESS) ttsEvent(id, "error");
            }
        }

        @JavascriptInterface
        public void cancel() {
            if (ttsReady) tts.stop();
        }
    }
}
