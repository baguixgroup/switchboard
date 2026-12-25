package com.baguixgroup.tiwizi;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

/**
 * Tiwizi for Android: opens your Tiwizi hub's dashboard.
 *
 * First run asks for the hub's address and the 6-digit pairing code shown on the hub
 * (Connections, then Connect a computer, then Phone). The code is traded for the hub token once;
 * the token is kept in this app's private storage.
 */
public class MainActivity extends Activity {
    private static final int PICK_FILE = 1;
    private static final int GREEN = Color.parseColor("#173D35");
    private static final int CREAM = Color.parseColor("#F8F5ED");

    private SharedPreferences prefs;
    private FrameLayout root;
    private WebView web;
    private ValueCallback<Uri[]> pendingFiles;
    private final Handler main = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = getSharedPreferences("tiwizi", Context.MODE_PRIVATE);
        root = new FrameLayout(this);
        root.setBackgroundColor(CREAM);
        setContentView(root);
        if (hub().isEmpty() || token().isEmpty()) showConnect(null);
        else openDashboard();
    }

    private String hub() { return prefs.getString("hub", ""); }
    private String token() { return prefs.getString("token", ""); }

    /** "192.168.1.20" -> "http://192.168.1.20:8765"; keeps any scheme or port you typed. */
    static String normalize(String raw) {
        String s = raw.trim();
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        if (s.isEmpty()) return s;
        if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://" + s;
        Uri u = Uri.parse(s);
        if (u.getPort() == -1 && "http".equals(u.getScheme())) s = s.replaceFirst("^(http://[^/]+)", "$1:8765");
        return s;
    }

    // ---- connect screen ---------------------------------------------------------------------

    private void showConnect(String error) {
        if (web != null) { web.destroy(); web = null; }
        root.removeAllViews();
        int pad = dp(24);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(pad, dp(56), pad, pad);

        TextView title = text("Connect to your Tiwizi hub", 24, true);
        col.addView(title);
        TextView help = text("On a computer, open Tiwizi, go to Connections, then Connect a computer, "
                + "and choose Phone. It shows the address and a 6-digit pairing code.", 15, false);
        help.setPadding(0, dp(8), 0, dp(20));
        col.addView(help);

        col.addView(text("Hub address", 14, true));
        EditText address = new EditText(this);
        address.setHint("192.168.1.20:8765");
        address.setSingleLine(true);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setText(hub().replaceFirst("^http://", ""));
        col.addView(address);

        TextView codeLabel = text("Pairing code", 14, true);
        codeLabel.setPadding(0, dp(16), 0, 0);
        col.addView(codeLabel);
        EditText code = new EditText(this);
        code.setHint("123456 (or paste the hub token)");
        code.setSingleLine(true);
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        col.addView(code);

        TextView status = text(error == null ? "" : error, 14, false);
        status.setTextColor(Color.parseColor("#B3261E"));
        status.setPadding(0, dp(12), 0, 0);
        col.addView(status);

        Button go = new Button(this);
        go.setText("Connect");
        go.setTextColor(Color.WHITE);
        go.setBackgroundColor(GREEN);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(52));
        lp.topMargin = dp(16);
        col.addView(go, lp);
        go.setOnClickListener(v -> {
            String h = normalize(address.getText().toString());
            String c = code.getText().toString().trim();
            if (h.isEmpty() || c.isEmpty()) { status.setText("Enter the hub address and the pairing code."); return; }
            go.setEnabled(false);
            status.setTextColor(Color.DKGRAY);
            status.setText("Connecting…");
            new Thread(() -> {
                String err;
                String tok = null;
                try { tok = c.replaceAll("\\D", "").length() == c.replaceAll("\\s", "").length() && c.length() <= 12 ? pair(h, c) : check(h, c); err = null; }
                catch (Exception e) { err = e.getMessage() == null ? "Couldn't reach the hub at " + h : e.getMessage(); }
                final String fe = err, ft = tok;
                main.post(() -> {
                    go.setEnabled(true);
                    if (fe != null) { status.setTextColor(Color.parseColor("#B3261E")); status.setText(fe); return; }
                    prefs.edit().putString("hub", h).putString("token", ft).apply();
                    openDashboard();
                });
            }).start();
        });

        ScrollView scroll = new ScrollView(this);
        scroll.addView(col);
        root.addView(scroll);
    }

    /** Trades the pairing code for the hub token (POST /api/pair). */
    private String pair(String hub, String code) throws Exception {
        JSONObject body = new JSONObject();
        body.put("code", code);
        body.put("name", "Tiwizi on " + Build.MANUFACTURER + " " + Build.MODEL);
        HttpURLConnection c = (HttpURLConnection) new URL(hub + "/api/pair").openConnection();
        c.setConnectTimeout(8000);
        c.setReadTimeout(15000);
        c.setRequestMethod("POST");
        c.setRequestProperty("Content-Type", "application/json");
        c.setDoOutput(true);
        try (OutputStream o = c.getOutputStream()) { o.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
        int status = c.getResponseCode();
        String text = read(status < 400 ? c.getInputStream() : c.getErrorStream());
        if (status == 403) throw new Exception("That code is wrong or has expired. Get a new one on the hub.");
        if (status >= 400) throw new Exception(detail(text, "The hub refused the code (" + status + ")."));
        return new JSONObject(text).getString("token");
    }

    /** A pasted token: check it against the hub before saving it. */
    private String check(String hub, String token) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(hub + "/api/status").openConnection();
        c.setConnectTimeout(8000);
        c.setReadTimeout(15000);
        c.setRequestProperty("Authorization", "Bearer " + token);
        int status = c.getResponseCode();
        if (status == 401 || status == 403) throw new Exception("The hub didn't accept that token.");
        return token;
    }

    private static String read(InputStream in) throws Exception {
        if (in == null) return "";
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
        in.close();
        return out.toString("UTF-8");
    }

    private static String detail(String body, String fallback) {
        try { return new JSONObject(body).getString("detail"); } catch (Exception e) { return fallback; }
    }

    // ---- dashboard ------------------------------------------------------------------------------

    private void openDashboard() {
        root.removeAllViews();
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUserAgentString(s.getUserAgentString() + " TiwiziAndroid/1");
        CookieManager.getInstance().setAcceptCookie(true);
        web.setBackgroundColor(CREAM);
        final String hub = hub();
        final String host = Uri.parse(hub).getHost();

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (host != null && host.equalsIgnoreCase(u.getHost())) return false;
                openOutside(u);  // ChatGPT, Grok, docs, share links: your browser or their apps
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) showOffline(hub);
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (pendingFiles != null) pendingFiles.onReceiveValue(null);
                pendingFiles = cb;
                try { startActivityForResult(params.createIntent(), PICK_FILE); }
                catch (ActivityNotFoundException e) { pendingFiles = null; return false; }
                return true;
            }

            @Override
            public boolean onCreateWindow(WebView v, boolean dialog, boolean gesture, android.os.Message msg) {
                // target=_blank: let a throwaway view resolve the URL, then route it like any other link.
                WebView probe = new WebView(MainActivity.this);
                probe.setWebViewClient(new WebViewClient() {
                    @Override
                    public boolean shouldOverrideUrlLoading(WebView pv, WebResourceRequest req) {
                        Uri u = req.getUrl();
                        if (host != null && host.equalsIgnoreCase(u.getHost())) web.loadUrl(u.toString());
                        else openOutside(u);
                        pv.destroy();
                        return true;
                    }
                });
                ((WebView.WebViewTransport) msg.obj).setWebView(probe);
                msg.sendToTarget();
                return true;
            }
        });
        web.setDownloadListener((url, ua, disposition, mime, length) -> download(url, disposition, mime));
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        String start = hub + "/?token=" + enc(token());
        web.loadUrl(start);
    }

    private void showOffline(String hub) {
        if (web != null) { web.destroy(); web = null; }
        root.removeAllViews();
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER);
        col.setPadding(dp(24), dp(24), dp(24), dp(24));
        col.addView(text("Can't reach your hub", 22, true));
        TextView t = text("Tiwizi couldn't open " + hub + ". Check that the hub computer is on and that this phone is "
                + "on the same Wi-Fi (or on Tailscale).", 15, false);
        t.setPadding(0, dp(8), 0, dp(20));
        t.setGravity(Gravity.CENTER);
        col.addView(t);
        Button retry = new Button(this);
        retry.setText("Try again");
        retry.setOnClickListener(v -> openDashboard());
        col.addView(retry);
        Button change = new Button(this);
        change.setText("Connect to a different hub");
        change.setOnClickListener(v -> showConnect(null));
        col.addView(change);
        root.addView(col, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    private void openOutside(Uri u) {
        try { startActivity(new Intent(Intent.ACTION_VIEW, u)); }
        catch (ActivityNotFoundException e) { Toast.makeText(this, "No app can open " + u, Toast.LENGTH_LONG).show(); }
    }

    /** Answers exported as PDF, Word or Markdown go to Downloads. */
    private void download(String url, String disposition, String mime) {
        try {
            String name = URLUtil.guessFileName(url, disposition, mime);
            DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url));
            String cookies = CookieManager.getInstance().getCookie(url);
            if (cookies != null) r.addRequestHeader("Cookie", cookies);
            r.addRequestHeader("Authorization", "Bearer " + token());
            r.setMimeType(mime);
            r.setTitle(name);
            r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            if (Build.VERSION.SDK_INT >= 29) r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            else r.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);  // no storage permission needed
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(r);
            Toast.makeText(this, "Saving " + name + " to Downloads", Toast.LENGTH_SHORT).show();
        } catch (Exception e) {
            Toast.makeText(this, "Couldn't download: " + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == PICK_FILE && pendingFiles != null) {
            pendingFiles.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            pendingFiles = null;
            return;
        }
        super.onActivityResult(request, result, data);
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    // ---- helpers ---------------------------------------------------------------------------------

    private TextView text(String s, int sp, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(bold ? GREEN : Color.DKGRAY);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private static String enc(String s) {
        try { return URLEncoder.encode(s, "UTF-8"); } catch (Exception e) { return s; }
    }
}
