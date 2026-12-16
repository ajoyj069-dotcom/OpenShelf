package com.openshelf.mobile;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.Context;
import android.content.res.ColorStateList;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public class MainActivity extends Activity {
    private static final String DEFAULT_SERVER = ""; // user-provided HTTPS OpenShelf server
    private final Handler handler = new Handler(Looper.getMainLooper());
    private EditText server, urls;
    private Spinner mode, quality;
    private CheckBox photos, videos, permission;
    private TextView status, capabilities, history;
    private Button downloadButton;
    private String latestArchive = null, latestJobId = null;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        buildScreen();
        refresh();
    }

    private int dp(float v) { return (int)(v * getResources().getDisplayMetrics().density + .5f); }
    private TextView label(String value, int size, boolean bold) {
        TextView t = new TextView(this);
        t.setText(value); t.setTextSize(size); t.setTextColor(0xFF202923);
        t.setPadding(0, dp(6), 0, dp(6));
        if (bold) t.setTypeface(android.graphics.Typeface.DEFAULT, android.graphics.Typeface.BOLD);
        return t;
    }
    private void add(LinearLayout parent, View child) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.bottomMargin = dp(7); parent.addView(child, p);
    }
    private EditText field(String hint, String value, int lines) {
        EditText e = new EditText(this); e.setHint(hint); e.setText(value);
        e.setTextSize(15); e.setPadding(dp(12), dp(8), dp(12), dp(8));
        e.setBackgroundTintList(ColorStateList.valueOf(0xFF84948A));
        e.setGravity(Gravity.TOP | Gravity.START); e.setMinLines(lines);
        return e;
    }
    private Button button(String text) {
        Button b = new Button(this); b.setText(text); b.setAllCaps(false); return b;
    }
    private Spinner choices(String... values) {
        Spinner s = new Spinner(this);
        ArrayAdapter<String> a = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, values);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item); s.setAdapter(a); return s;
    }
    private void buildScreen() {
        ScrollView scroll = new ScrollView(this);
        LinearLayout root = new LinearLayout(this); root.setOrientation(1);
        root.setPadding(dp(20), dp(20), dp(20), dp(28)); root.setBackgroundColor(0xFFF5F4EF);
        scroll.addView(root); setContentView(scroll);
        add(root, label("OpenShelf", 30, true));
        add(root, label("Public media archive · Android", 14, false));
        add(root, label("SERVER URL (HTTPS)", 12, true));
        server = field("https://your-openshelf-server", DEFAULT_SERVER, 1); server.setSingleLine(true); add(root, server);
        add(root, label("Paste public Instagram or Facebook profile, page or post URLs. Profile collection is capped by the server (default 25 items per job).", 13, false));
        add(root, label("MEDIA URLS", 12, true));
        urls = field("One URL per line", "", 4); add(root, urls);
        add(root, label("JOB TYPE", 12, true)); mode = choices("Single post", "Bulk / profile collection"); add(root, mode);
        add(root, label("VIDEO QUALITY", 12, true)); quality = choices("Best available", "1080p max", "720p max"); add(root, quality);
        photos = new CheckBox(this); photos.setText("Photos"); photos.setChecked(true); add(root, photos);
        videos = new CheckBox(this); videos.setText("Videos"); videos.setChecked(true); add(root, videos);
        permission = new CheckBox(this); permission.setText("I own this media or have permission to save it"); add(root, permission);
        Button submit = button("Queue download"); add(root, submit); submit.setOnClickListener(v -> submit());
        status = label("Ready. Check the server connection.", 14, false); add(root, status);
        add(root, label("SERVER CAPABILITIES", 12, true));
        capabilities = label("Checking…", 13, false); add(root, capabilities);
        Button refresh = button("Refresh jobs"); add(root, refresh); refresh.setOnClickListener(v -> refresh());
        add(root, label("RECENT JOBS", 12, true));
        history = label("No jobs loaded.", 14, false); add(root, history);
        downloadButton = button("Download latest ZIP archive"); downloadButton.setVisibility(View.GONE);
        add(root, downloadButton);
        downloadButton.setOnClickListener(v -> downloadArchive());
        add(root, label("No social passwords, cookies or session tokens are used. Private accounts, private groups and login-gated content are not supported and cannot be bypassed. Respect rights, privacy and platform terms.", 12, false));
    }
    private String base() { return server.getText().toString().trim().replaceAll("/+$", ""); }
    private String qualityCode() {
        switch (quality.getSelectedItemPosition()) {
            case 1: return "1080p";
            case 2: return "720p";
            default: return "best";
        }
    }
    private interface Callback { void done(String body, Exception error); }
    private void request(String path, String method, JSONObject payload, Callback callback) {
        String endpoint = base() + path;
        new Thread(() -> {
            HttpURLConnection c = null; String result = ""; Exception failure = null;
            try {
                if (!endpoint.startsWith("https://")) throw new Exception("Enter an HTTPS server URL.");
                c = (HttpURLConnection)new URL(endpoint).openConnection();
                c.setRequestMethod(method); c.setConnectTimeout(15000); c.setReadTimeout(30000);
                c.setRequestProperty("Accept", "application/json");
                if (payload != null) {
                    c.setDoOutput(true); c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                    try (OutputStream out = c.getOutputStream()) { out.write(payload.toString().getBytes(StandardCharsets.UTF_8)); }
                }
                int code = c.getResponseCode();
                InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
                if (in != null) {
                    StringBuilder b = new StringBuilder();
                    try (BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
                        String line; while ((line = reader.readLine()) != null) b.append(line);
                    }
                    result = b.toString();
                }
                if (code < 200 || code >= 300) {
                    String detail = result;
                    try { detail = new JSONObject(result).optString("detail", result); } catch (Exception ignored) {}
                    throw new Exception("HTTP " + code + ": " + detail);
                }
            } catch (Exception e) { failure = e; }
            finally { if (c != null) c.disconnect(); }
            final String body = result; final Exception err = failure;
            handler.post(() -> callback.done(body, err));
        }).start();
    }
    private void submit() {
        if (!permission.isChecked()) { status.setText("Confirm you have permission to save this media."); return; }
        JSONArray links = new JSONArray();
        for (String line : urls.getText().toString().split("[\\n,;]+")) if (!line.trim().isEmpty()) links.put(line.trim());
        if (links.length() == 0) { status.setText("Paste at least one public URL."); return; }
        boolean bulk = mode.getSelectedItemPosition() == 1;
        if (!bulk && links.length() != 1) { status.setText("Single post mode accepts one URL. Select Bulk for multiple links."); return; }
        JSONArray media = new JSONArray();
        if (photos.isChecked()) media.put("photos"); if (videos.isChecked()) media.put("videos");
        if (media.length() == 0) { status.setText("Choose Photos, Videos or both."); return; }
        try {
            JSONObject payload = new JSONObject();
            payload.put("urls", links); payload.put("mode", bulk ? "bulk" : "single");
            payload.put("quality", qualityCode()); payload.put("media", media);
            payload.put("confirm_permission", true);
            status.setText("Submitting…");
            request("/api/jobs", "POST", payload, (body, error) -> {
                if (error != null) { status.setText("Queue failed: " + error.getMessage()); return; }
                try {
                    JSONObject job = new JSONObject(body);
                    status.setText("Queued " + job.optString("id") + " · " + job.optInt("total_urls") + " link(s)");
                    urls.setText(""); hideKeyboard(); loadJobs();
                } catch (Exception e) { status.setText("Job submitted, but response was unreadable."); }
            });
        } catch (Exception e) { status.setText(e.getMessage()); }
    }
    private void refresh() {
        request("/api/capabilities", "GET", null, (body, error) -> {
            if (error != null) capabilities.setText("Server unavailable: " + error.getMessage());
            else {
                try {
                    JSONObject data = new JSONObject(body), platforms = data.optJSONObject("platforms");
                    StringBuilder names = new StringBuilder();
                    if (platforms != null) { java.util.Iterator<String> it = platforms.keys(); while (it.hasNext()) { if (names.length()>0) names.append(", "); names.append(it.next()); } }
                    capabilities.setText(data.optString("access") + "\nPlatforms: " + names
                        + "\nQuality: " + data.optJSONArray("quality_presets") + " · Max items/job: " + data.optInt("max_items_per_job"));
                } catch (Exception e) { capabilities.setText("Connected; capability response could not be parsed."); }
            }
        });
        loadJobs();
    }
    private void loadJobs() {
        request("/api/jobs?limit=20", "GET", null, (body, error) -> {
            if (error != null) { history.setText("Could not load jobs: " + error.getMessage()); return; }
            try {
                JSONArray items = new JSONArray(body);
                StringBuilder out = new StringBuilder(); latestArchive = null; latestJobId = null;
                if (items.length() == 0) out.append("No downloads yet.");
                else for (int i = 0; i < items.length(); i++) {
                    JSONObject job = items.getJSONObject(i); String id = job.optString("id");
                    out.append(job.optString("status").toUpperCase()).append(" · ")
                       .append(id.substring(0, Math.min(8, id.length()))).append(" · ")
                       .append(job.optInt("progress_done")).append('/').append(job.optInt("progress_total")).append(" links\n")
                       .append(job.optString("message", "")).append("\n");
                    if (!job.isNull("error")) out.append(job.optString("error")).append("\n");
                    out.append("\n");
                    String archive = job.optString("download_url", "");
                    if (latestArchive == null && !archive.isEmpty() && !"null".equals(archive)) { latestArchive = archive; latestJobId = id; }
                }
                history.setText(out.toString());
                downloadButton.setVisibility(latestArchive == null ? View.GONE : View.VISIBLE);
            } catch (Exception e) { history.setText("Could not parse job history."); }
        });
    }
    private void downloadArchive() {
        if (latestArchive == null) return;
        try {
            String url = latestArchive.startsWith("http") ? latestArchive : base() + latestArchive;
            DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
            req.setTitle("OpenShelf ZIP archive"); req.setDescription("Saving completed media archive");
            req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            req.setDestinationInExternalPublicDir(android.os.Environment.DIRECTORY_DOWNLOADS,
                "openshelf-" + latestJobId.substring(0, Math.min(8, latestJobId.length())) + ".zip");
            ((DownloadManager)getSystemService(Context.DOWNLOAD_SERVICE)).enqueue(req);
            status.setText("Archive download started. Check Android Downloads.");
        } catch (Exception e) { status.setText("Download failed: " + e.getMessage()); }
    }
    private void hideKeyboard() {
        try { ((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(urls.getWindowToken(), 0); }
        catch (Exception ignored) {}
    }
}
