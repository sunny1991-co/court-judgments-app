package in.courtjudgments.app;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Map;
import java.util.zip.GZIPInputStream;

/**
 * Court Judgments: a small viewer for public Indian court judgment datasets.
 * UI is local HTML/JS (assets/www). Data files are fetched through a local
 * proxy path (/data?u=...) so they can be cached on the phone and gunzipped.
 * Only the project's own data release and the public dataset buckets are allowed.
 */
public class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String[] ALLOWED = {
            "https://github.com/sunny1991-co/court-judgments-app/releases/download/",
            "https://kaagazkit.pages.dev/",
            "https://kaagazkit-faisla.pages.dev/",   // old address, now redirects to the one above
            "https://indian-supreme-court-judgments.s3.amazonaws.com/",
            "https://indian-supreme-court-judgments.s3.ap-south-1.amazonaws.com/",
            "https://indian-high-court-judgments.s3.amazonaws.com/",
            "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/",
            // MP High Court's own judgment PDFs (English, and the official Hindi translations)
            "https://mphc.gov.in/storage/upload/",
            "https://mphc.gov.in/upload/",
            "https://mphc.gov.in/order_translated/",
            // Rajasthan High Court's official Hindi translations (Jodhpur and Jaipur benches)
            "https://hcraj.nic.in/rhcjodh240618/orders/",
            "https://hcraj.nic.in/jaipur/orders/",
    };
    private static final long CACHE_MS = 6L * 3600 * 1000;
    private WebView web;
    private WebView printView;
    private android.print.PrintJob activePrint;
    private android.webkit.ValueCallback<Uri[]> fileCb;
    private static final int PICK_FILE = 41;
    private final Map<String, com.google.mlkit.nl.translate.Translator> translators = new HashMap<>();

    static boolean allowed(String url) {
        if (url == null) return false;
        // A prefix match alone would let "releases/download/../../../other/repo/..." or an encoded
        // "%2e%2e" reach a different path once the server normalises it. Reject dot segments,
        // backslashes, credentials, explicit ports and fragments before comparing prefixes.
        try {
            java.net.URI u = new java.net.URI(url);
            if (!"https".equals(u.getScheme()) || u.getRawUserInfo() != null || u.getPort() != -1 || u.getRawFragment() != null) return false;
            String path = u.getPath();
            if (path == null || path.contains("\\") || ("/" + path + "/").contains("/../") || ("/" + path + "/").contains("/./")) return false;
        } catch (Exception e) {
            return false;
        }
        for (String p : ALLOWED) if (url.startsWith(p)) return true;
        return false;
    }

    /** Our own PDF month bundles: GitHub Releases of this repository and the Hugging Face dataset. */
    static boolean bundleUrl(String url) {
        if (url == null || !url.matches("https://(github\\.com/sunny1991-co/court-judgments-app/releases/download/(mp|rj|up)-pdfs-\\d{4}|huggingface\\.co/datasets/ayansh0979/mp-high-court-judgments/resolve/main/pdfs/\\d{4})/\\d{4}-\\d{2}-\\d{3}\\.tar")) return false;
        try { return bundleHost(new URL(url)); } catch (Exception e) { return false; }
    }

    /** Where those bundles are served from after a redirect. */
    static boolean bundleHost(URL u) {
        if (!"https".equalsIgnoreCase(u.getProtocol()) || u.getUserInfo() != null || (u.getPort() != -1 && u.getPort() != 443)) return false;
        String h = u.getHost().toLowerCase(java.util.Locale.ROOT);
        return h.equals("github.com") || h.equals("release-assets.githubusercontent.com") || h.equals("objects.githubusercontent.com")
            || h.equals("huggingface.co") || h.endsWith(".hf.co");
    }

    static boolean translationPdfHost(URL u, boolean githubRedirect) {
        if (!"https".equalsIgnoreCase(u.getProtocol()) || u.getUserInfo() != null || (u.getPort() != -1 && u.getPort() != 443)) return false;
        String h = u.getHost().toLowerCase(java.util.Locale.ROOT);
        if (allowed(u.toExternalForm())) return true;
        if (githubRedirect && (h.equals("release-assets.githubusercontent.com") || h.equals("objects.githubusercontent.com"))) return true;
        return h.equals("upload.indiacode.nic.in") || h.equals("www.mphc.gov.in") || h.equals("mphc.gov.in") || h.equals("portal.mphc.gov.in") || h.equals("indiacode.nic.in") || h.equals("www.indiacode.nic.in") ||
            h.equals("indiacode.gov.in") || h.equals("www.indiacode.gov.in") ||
            h.equals("egazette.gov.in") || h.equals("www.egazette.gov.in") ||
            h.equals("egazette.nic.in") || h.equals("www.egazette.nic.in") ||
            h.equals("legislative.gov.in") || h.equals("www.legislative.gov.in") ||
            h.equals("lawmin.gov.in") || h.equals("www.lawmin.gov.in") ||
            h.equals("thc.nic.in") || h.equals("scr.sci.gov.in") || h.equals("www.sci.gov.in");
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        final WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        web.setWebChromeClient(new WebChromeClient() {
            // <input type="file"> for the PDF tools: the phone's own file picker (no storage permission needed)
            @Override
            public boolean onShowFileChooser(WebView v, android.webkit.ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE);
                String[] types = params.getAcceptTypes();
                java.util.List<String> mimes = new java.util.ArrayList<>();
                if (types != null) for (String t : types) if (t != null && t.contains("/")) mimes.add(t);
                i.setType(mimes.size() == 1 ? mimes.get(0) : "*/*");
                if (mimes.size() > 1) i.putExtra(Intent.EXTRA_MIME_TYPES, mimes.toArray(new String[0]));
                if (params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                try {
                    startActivityForResult(Intent.createChooser(i, "File chunein"), PICK_FILE);
                } catch (Exception e) {
                    fileCb = null;
                    return false;
                }
                return true;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (HOST.equals(u.getHost()) && "/data".equals(u.getPath())) {
                    return dataResponse(u.getQueryParameter("u"), "1".equals(u.getQueryParameter("fresh")));
                }
                return loader.shouldInterceptRequest(u);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (HOST.equals(u.getHost())) return false;
                openExternal(u.toString());  // any other link opens outside the app
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "Native");
        web.loadUrl("https://" + HOST + "/assets/www/index.html");
    }

    private WebResourceResponse dataResponse(String url, boolean fresh) {
        Map<String, String> headers = new HashMap<>();
        headers.put("Access-Control-Allow-Origin", "*");
        headers.put("Cache-Control", "no-store");
        try {
            if (!allowed(url)) throw new SecurityException("URL not allowed");
            File f = cached(url, fresh);
            InputStream in = new FileInputStream(f);
            if (url.endsWith(".gz")) in = new GZIPInputStream(in, 65536);
            return new WebResourceResponse("application/json", "utf-8", 200, "OK", headers, in);
        } catch (Exception e) {
            byte[] msg = ("{\"error\":\"" + e.getClass().getSimpleName() + "\"}").getBytes(StandardCharsets.UTF_8);
            return new WebResourceResponse("application/json", "utf-8", 502, "Bad Gateway", headers,
                    new ByteArrayInputStream(msg));
        }
    }

    /** Cache judgment files for six hours and the manifest for 30 minutes; stale copy if offline. */
    private File cached(String url, boolean fresh) throws Exception {
        File dir = new File(getFilesDir(), "data");
        if (!dir.exists() && !dir.mkdirs()) throw new IllegalStateException("no dir");
        File f = new File(dir, sha1(url));
        boolean young = f.exists() && System.currentTimeMillis() - f.lastModified() < (url.endsWith("/manifest.json") ? 30L * 60 * 1000 : CACHE_MS);
        if (young && !fresh) return f;
        File tmp = new File(dir, f.getName() + ".part");
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            c.setInstanceFollowRedirects(true);
            c.setConnectTimeout(20000);
            c.setReadTimeout(60000);
            c.setRequestProperty("User-Agent", "CourtJudgmentsApp/1");
            int code = c.getResponseCode();
            if (code != 200) throw new IllegalStateException("HTTP " + code);
            try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            if (!tmp.renameTo(f)) throw new IllegalStateException("rename");
            return f;
        } catch (Exception e) {
            tmp.delete();
            if (f.exists()) return f;  // offline: use the older copy
            throw e;
        }
    }

    private static String sha1(String s) throws Exception {
        byte[] d = MessageDigest.getInstance("SHA-1").digest(s.getBytes(StandardCharsets.UTF_8));
        StringBuilder b = new StringBuilder();
        for (byte x : d) b.append(String.format("%02x", x));
        return b.toString();
    }

    private void openExternal(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "Is link ko kholne wala app nahi mila", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == PICK_FILE && fileCb != null) {
            Uri[] out = null;
            if (res == RESULT_OK && data != null) {
                if (data.getClipData() != null) {
                    int n = data.getClipData().getItemCount();
                    out = new Uri[n];
                    for (int k = 0; k < n; k++) out[k] = data.getClipData().getItemAt(k).getUri();
                } else if (data.getData() != null) {
                    out = new Uri[]{data.getData()};
                }
            }
            fileCb.onReceiveValue(out);
            fileCb = null;
            return;
        }
        super.onActivityResult(req, res, data);
    }

    @Override
    protected void onDestroy() {
        for (com.google.mlkit.nl.translate.Translator t : translators.values()) t.close();
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (web == null) { super.onBackPressed(); return; }
        web.evaluateJavascript("window.aiBack&&window.aiBack()", v -> {
            if ("true".equals(v)) return;
            if (web.canGoBack()) web.goBack(); else finish();
        });
    }

    private void cb(String id, JSONObject o) {
        final String js = "window.NativeCb&&window.NativeCb(" + JSONObject.quote(id) + "," + o.toString() + ")";
        runOnUiThread(() -> web.evaluateJavascript(js, null));
    }

    class Bridge {
        /** A judgment PDF (allowed dataset hosts only) as base64, max 20 MB. */
        @JavascriptInterface
        public void fetchPdf(String id, String url) {
            new Thread(() -> {
                JSONObject o = new JSONObject();
                try {
                    if (!allowed(url)) throw new SecurityException("not allowed");
                    HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                    c.setConnectTimeout(20000);
                    c.setReadTimeout(120000);
                    int code = c.getResponseCode();
                    if (code != 200) throw new IllegalStateException("HTTP " + code);
                    java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
                    try (InputStream in = c.getInputStream()) {
                        byte[] buf = new byte[65536];
                        int n;
                        while ((n = in.read(buf)) > 0) {
                            bo.write(buf, 0, n);
                            if (bo.size() > 20 * 1024 * 1024) throw new IllegalStateException("PDF 20 MB se badi");
                        }
                    }
                    o.put("b64", android.util.Base64.encodeToString(bo.toByteArray(), android.util.Base64.NO_WRAP));
                } catch (Exception e) {
                    try { o.put("error", String.valueOf(e.getMessage())); } catch (Exception ignored) { }
                }
                cb(id, o);
            }).start();
        }

        // Document translation is separate from the data proxy. Never fetch arbitrary/private URLs.
        @JavascriptInterface
        public void fetchTranslationPdf(String id, String url) {
            new Thread(() -> {
                JSONObject o = new JSONObject();
                HttpURLConnection c = null;
                try {
                    URL current = new URL(url);
                    if (!translationPdfHost(current, false)) throw new SecurityException("source not supported");
                    int code = 0;
                    for (int i = 0; i <= 5; i++) {
                        c = (HttpURLConnection) current.openConnection();
                        c.setInstanceFollowRedirects(false);
                        c.setConnectTimeout(20000);
                        c.setReadTimeout(60000);
                        c.setRequestProperty("Accept", "application/pdf, application/octet-stream");
                        code = c.getResponseCode();
                        if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                            String next = c.getHeaderField("Location");
                            URL target = next == null ? null : new URL(current, next);
                            boolean github = current.getHost().equalsIgnoreCase("github.com") || current.getHost().equalsIgnoreCase("release-assets.githubusercontent.com") || current.getHost().equalsIgnoreCase("objects.githubusercontent.com");
                            if (target == null || !translationPdfHost(target, github)) throw new SecurityException("redirect not supported");
                            c.disconnect(); c = null; current = target; continue;
                        }
                        break;
                    }
                    if (c == null || code != 200) throw new IllegalStateException("HTTP " + code);
                    final int max = 20 * 1024 * 1024;
                    if (c.getContentLengthLong() > max) throw new IllegalStateException("PDF exceeds 20 MB");
                    java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
                    try (InputStream in = c.getInputStream()) {
                        byte[] buf = new byte[65536]; int n;
                        while ((n = in.read(buf)) != -1) {
                            if (bo.size() + n > max) throw new IllegalStateException("PDF exceeds 20 MB");
                            bo.write(buf, 0, n);
                        }
                    }
                    byte[] bytes = bo.toByteArray();
                    // PDF header may appear within the first 1024 bytes.
                    String header = new String(bytes, 0, Math.min(bytes.length, 1024), StandardCharsets.US_ASCII);
                    if (!header.contains("%PDF-")) throw new IllegalStateException("not a PDF");
                    o.put("b64", android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP));
                } catch (Exception e) {
                    try { o.put("error", String.valueOf(e.getMessage())); } catch (Exception ignored) { }
                } finally { if (c != null) c.disconnect(); }
                cb(id, o);
            }).start();
        }

        /** One of our own judgment PDFs, read out of its tar month bundle by an HTTP range (eCourts stopped
         *  serving single High Court PDFs on 29-12-2026). Only our bundles and their download hosts; the bytes
         *  must be exactly the asked size (the page checks their SHA-256 before opening them). */
        @JavascriptInterface
        public void fetchRange(String id, String url, double offset, double size) {
            new Thread(() -> {
                JSONObject o = new JSONObject();
                HttpURLConnection c = null;
                try {
                    if (!bundleUrl(url)) throw new SecurityException("source not supported");
                    long off = (long) offset, n = (long) size;
                    if (off < 0 || n <= 0 || n > 20L * 1024 * 1024 || off != offset || n != size) throw new IllegalArgumentException("range");
                    URL current = new URL(url);
                    int code = 0;
                    for (int i = 0; i <= 5; i++) {
                        c = (HttpURLConnection) current.openConnection();
                        c.setInstanceFollowRedirects(false);
                        c.setConnectTimeout(20000);
                        c.setReadTimeout(60000);
                        c.setRequestProperty("Range", "bytes=" + off + "-" + (off + n - 1));
                        code = c.getResponseCode();
                        if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                            String next = c.getHeaderField("Location");
                            URL target = next == null ? null : new URL(current, next);
                            if (target == null || !bundleHost(target)) throw new SecurityException("redirect not supported");
                            c.disconnect(); c = null; current = target; continue;
                        }
                        break;
                    }
                    if (c == null || code != 206) throw new IllegalStateException("HTTP " + code);
                    byte[] bytes = new byte[(int) n];
                    int got = 0;
                    try (InputStream in = c.getInputStream()) {
                        int r;
                        while (got < n && (r = in.read(bytes, got, (int) n - got)) != -1) got += r;
                    }
                    if (got != n) throw new IllegalStateException("short read");
                    o.put("b64", android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP));
                } catch (Exception e) {
                    try { o.put("error", String.valueOf(e.getMessage())); } catch (Exception ignored) { }
                } finally { if (c != null) c.disconnect(); }
                cb(id, o);
            }).start();
        }

        /** Save a text file (translation / summary) to Downloads/Judgments. */
        @JavascriptInterface
        public void saveText(String id, String name, String text) {
            new Thread(() -> {
                boolean ok = false;
                try {
                    String safe = name.replaceAll("[^A-Za-z0-9._-]", "_");
                    byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
                    if (android.os.Build.VERSION.SDK_INT >= 29) {
                        android.content.ContentValues cv = new android.content.ContentValues();
                        cv.put(android.provider.MediaStore.MediaColumns.DISPLAY_NAME, safe);
                        cv.put(android.provider.MediaStore.MediaColumns.MIME_TYPE, "text/plain");
                        cv.put(android.provider.MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Judgments");
                        Uri u = getContentResolver().insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                        if (u != null) try (OutputStream os = getContentResolver().openOutputStream(u)) { os.write(bytes); ok = true; }
                    } else {
                        File dir = new File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "Judgments");
                        if (dir.exists() || dir.mkdirs()) try (OutputStream os = new FileOutputStream(new File(dir, safe))) { os.write(bytes); ok = true; }
                    }
                } catch (Exception ignored) { }
                JSONObject o = new JSONObject();
                try { o.put("ok", ok); } catch (Exception ignored) { }
                cb(id, o);
            }).start();
        }

        /** Save a text-based file (e.g. a Word .doc draft) to Downloads/Advocate with the given type. */
        @JavascriptInterface
        public void saveFile(String id, String name, String mime, String text) {
            new Thread(() -> {
                boolean ok = false;
                try {
                    String safe = name.replaceAll("[^A-Za-z0-9._-]", "_");
                    String type = (mime == null || mime.isEmpty()) ? "text/plain" : mime;
                    byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
                    if (android.os.Build.VERSION.SDK_INT >= 29) {
                        android.content.ContentValues cv = new android.content.ContentValues();
                        cv.put(android.provider.MediaStore.MediaColumns.DISPLAY_NAME, safe);
                        cv.put(android.provider.MediaStore.MediaColumns.MIME_TYPE, type);
                        cv.put(android.provider.MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Advocate");
                        Uri u = getContentResolver().insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                        if (u != null) try (OutputStream os = getContentResolver().openOutputStream(u)) { os.write(bytes); ok = true; }
                    } else {
                        File dir = new File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "Advocate");
                        if (dir.exists() || dir.mkdirs()) try (OutputStream os = new FileOutputStream(new File(dir, safe))) { os.write(bytes); ok = true; }
                    }
                } catch (Exception ignored) { }
                JSONObject o = new JSONObject();
                try { o.put("ok", ok); } catch (Exception ignored) { }
                cb(id, o);
            }).start();
        }

        /** Save a binary file made on the phone (PDF tools) to Downloads/Advocate; data is base64, max 60 MB. */
        @JavascriptInterface
        public void saveB64(String id, String name, String mime, String b64) {
            new Thread(() -> {
                boolean ok = false;
                String err = "";
                try {
                    if (b64 == null || b64.length() > 80_000_000) throw new IllegalArgumentException("file bahut badi");
                    String safe = name.replaceAll("[^A-Za-z0-9._-]", "_");
                    String type = (mime == null || mime.isEmpty()) ? "application/octet-stream" : mime;
                    byte[] bytes = android.util.Base64.decode(b64, android.util.Base64.DEFAULT);
                    if (android.os.Build.VERSION.SDK_INT >= 29) {
                        android.content.ContentValues cv = new android.content.ContentValues();
                        cv.put(android.provider.MediaStore.MediaColumns.DISPLAY_NAME, safe);
                        cv.put(android.provider.MediaStore.MediaColumns.MIME_TYPE, type);
                        cv.put(android.provider.MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Advocate");
                        Uri u = getContentResolver().insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                        if (u != null) try (OutputStream os = getContentResolver().openOutputStream(u)) { os.write(bytes); ok = true; }
                    } else {
                        File dir = new File(getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "Advocate");
                        if (dir.exists() || dir.mkdirs()) try (OutputStream os = new FileOutputStream(new File(dir, safe))) { os.write(bytes); ok = true; }
                    }
                } catch (Exception e) { err = String.valueOf(e.getMessage()); }
                JSONObject o = new JSONObject();
                try { o.put("ok", ok); o.put("error", err); } catch (Exception ignored) { }
                cb(id, o);
            }).start();
        }

        /** Print HTML made on the phone from the user's own Word / Excel file (Save as PDF in the print dialog).
         *  Scripts off and network blocked in the print view; images only as data: URIs. */
        @JavascriptInterface
        public void printHtml(String title, String html) {
            if (html == null || html.length() > 30_000_000) return;
            runOnUiThread(() -> {
                try {
                    if (activePrint != null && !activePrint.isCompleted() && !activePrint.isCancelled() && !activePrint.isFailed()) { Toast.makeText(MainActivity.this, "Pehle print poora karein", Toast.LENGTH_SHORT).show(); return; }
                    if (printView != null) printView.destroy();
                    final WebView pv = new WebView(MainActivity.this); printView = pv;
                    pv.getSettings().setJavaScriptEnabled(false); pv.getSettings().setBlockNetworkLoads(true); pv.getSettings().setAllowFileAccess(false); pv.getSettings().setAllowContentAccess(false);
                    final String safeTitle = title == null ? "Advocate PDF" : title.replaceAll("[^A-Za-z0-9._ -]", "_");
                    pv.setWebViewClient(new WebViewClient() {
                        boolean started = false;
                        @Override public void onPageFinished(WebView v, String url) {
                            if (started || printView != pv) return; started = true;
                            android.print.PrintManager pm = (android.print.PrintManager) getSystemService(Context.PRINT_SERVICE);
                            if (pm != null) activePrint = pm.print(safeTitle, pv.createPrintDocumentAdapter(safeTitle), new android.print.PrintAttributes.Builder().setMediaSize(android.print.PrintAttributes.MediaSize.ISO_A4).build());
                        }
                    });
                    pv.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
                } catch (Exception e) { Toast.makeText(MainActivity.this, "Print nahi khula", Toast.LENGTH_SHORT).show(); }
            });
        }

        @JavascriptInterface
        public void openPdf(String url) {
            if (!allowed(url)) return;
            runOnUiThread(() -> openExternal(url));
        }

        /** Official court websites only (to cross-check a judgment by its CNR). */
        @JavascriptInterface
        public void openOfficial(String url, String cnr) {
            if (url == null || !(url.startsWith("https://services.ecourts.gov.in/")
                    || url.startsWith("https://judgments.ecourts.gov.in/")
                    || url.startsWith("https://www.sci.gov.in/"))) return;
            runOnUiThread(() -> {
                if (cnr != null && !cnr.isEmpty()) {
                    android.content.ClipboardManager cm =
                            (android.content.ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                    cm.setPrimaryClip(android.content.ClipData.newPlainText("CNR", cnr));
                    Toast.makeText(MainActivity.this, "CNR copy ho gaya: " + cnr + " — official site pe paste karo",
                            Toast.LENGTH_LONG).show();
                }
                openExternal(url);
            });
        }

        /** Print only locally supplied plain text; Android print dialog supports Save as PDF. */
        @JavascriptInterface
        public void printDraft(String title, String text) {
            if (text == null || text.length() > 500000) return;
            runOnUiThread(() -> {
                try {
                    if (activePrint != null && !activePrint.isCompleted() && !activePrint.isCancelled() && !activePrint.isFailed()) { Toast.makeText(MainActivity.this, "Pehle print poora karein", Toast.LENGTH_SHORT).show(); return; }
                    if (printView != null) printView.destroy();
                    final WebView pv = new WebView(MainActivity.this); printView = pv;
                    pv.getSettings().setJavaScriptEnabled(false); pv.getSettings().setBlockNetworkLoads(true); pv.getSettings().setAllowFileAccess(false); pv.getSettings().setAllowContentAccess(false);
                    final String safeTitle = title == null ? "Advocate Draft" : title.replaceAll("[^A-Za-z0-9._ -]", "_");
                    pv.setWebViewClient(new WebViewClient() {
                        boolean started = false;
                        @Override public void onPageFinished(WebView v, String url) {
                            if (started || printView != pv) return; started = true;
                            android.print.PrintManager pm = (android.print.PrintManager) getSystemService(Context.PRINT_SERVICE);
                            if (pm != null) activePrint = pm.print(safeTitle, pv.createPrintDocumentAdapter(safeTitle), new android.print.PrintAttributes.Builder().setMediaSize(android.print.PrintAttributes.MediaSize.ISO_A4).build());
                        }
                    });
                    String body = android.text.TextUtils.htmlEncode(text);
                    pv.loadDataWithBaseURL(null, "<html><head><meta charset=\"utf-8\"><style>body{font-family:sans-serif;font-size:13pt;line-height:1.6;margin:24px;white-space:pre-wrap;overflow-wrap:break-word}</style></head><body>" + body + "</body></html>", "text/html", "UTF-8", null);
                } catch (Exception e) { Toast.makeText(MainActivity.this, "Print nahi khula", Toast.LENGTH_SHORT).show(); }
            });
        }

        /** Same as download() but without a toast each time (for bulk downloads). */
        @JavascriptInterface
        public void downloadQuiet(String url, String name) {
            if (!allowed(url)) return;
            runOnUiThread(() -> enqueue(url, name, false));
        }

        @JavascriptInterface
        public void download(String url, String name) {
            if (!allowed(url)) return;
            runOnUiThread(() -> enqueue(url, name, true));
        }

        private void enqueue(String url, String name, boolean toast) {
            {
                try {
                    String safe = name.replaceAll("[^A-Za-z0-9._-]", "_");
                    if (!safe.toLowerCase().endsWith(".pdf")) safe += ".pdf";
                    DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url))
                            .setTitle(safe)
                            .setNotificationVisibility(toast ? DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
                                    : DownloadManager.Request.VISIBILITY_VISIBLE)
                            .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "Judgments/" + safe);
                    ((DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE)).enqueue(r);
                    if (toast) Toast.makeText(MainActivity.this, "Download shuru: Downloads/Judgments", Toast.LENGTH_SHORT).show();
                } catch (Exception e) {
                    if (toast) Toast.makeText(MainActivity.this, "Download nahi hua", Toast.LENGTH_SHORT).show();
                }
            }
        }

        /** PDF tools: open the made file in another app ("open") or send it ("share"). json = [{name, mime, b64}].
         *  Files go to cache/share (old ones removed first) and other apps get read access to just these URIs. */
        @JavascriptInterface
        public void shareFiles(String id, String json, String mode) {
            new Thread(() -> {
                JSONObject o = new JSONObject();
                try {
                    if (json == null || json.length() > 120_000_000) throw new IllegalArgumentException("file bahut badi");
                    org.json.JSONArray arr = new org.json.JSONArray(json);
                    if (arr.length() == 0 || arr.length() > 200) throw new IllegalArgumentException("files");
                    File dir = ShareProvider.dir(MainActivity.this);
                    if (!dir.exists() && !dir.mkdirs()) throw new IllegalStateException("cache");
                    File[] old = dir.listFiles();
                    if (old != null) for (File f : old) f.delete();
                    final java.util.ArrayList<Uri> uris = new java.util.ArrayList<>();
                    String type = null;
                    for (int i = 0; i < arr.length(); i++) {
                        JSONObject f = arr.getJSONObject(i);
                        String safe = f.optString("name", "file").replaceAll("[^A-Za-z0-9._-]", "_").replaceAll("^\\.+", "");
                        if (safe.isEmpty()) safe = "file";
                        if (safe.length() > 120) safe = safe.substring(safe.length() - 120);
                        try (OutputStream os = new FileOutputStream(new File(dir, safe))) { os.write(android.util.Base64.decode(f.getString("b64"), android.util.Base64.DEFAULT)); }
                        uris.add(Uri.parse("content://" + ShareProvider.AUTHORITY + "/" + safe));
                        String m = f.optString("mime", "application/octet-stream");
                        type = type == null || type.equals(m) ? m : "*/*";
                    }
                    final String t = type;
                    runOnUiThread(() -> {
                        try {
                            Intent i;
                            if ("open".equals(mode)) i = new Intent(Intent.ACTION_VIEW).setDataAndType(uris.get(0), t);
                            else if (uris.size() == 1) i = new Intent(Intent.ACTION_SEND).setType(t).putExtra(Intent.EXTRA_STREAM, uris.get(0));
                            else i = new Intent(Intent.ACTION_SEND_MULTIPLE).setType(t).putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris);
                            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                            if (uris.size() > 1) i.setClipData(android.content.ClipData.newRawUri("", uris.get(0)));
                            if (uris.size() > 1) for (int k = 1; k < uris.size(); k++) i.getClipData().addItem(new android.content.ClipData.Item(uris.get(k)));
                            startActivity(Intent.createChooser(i, "open".equals(mode) ? "Kholein" : "Bhejein").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
                        } catch (android.content.ActivityNotFoundException e) {
                            Toast.makeText(MainActivity.this, "Koi app nahi mila", Toast.LENGTH_SHORT).show();
                        }
                    });
                    o.put("ok", true);
                } catch (Exception e) {
                    try { o.put("ok", false); o.put("error", String.valueOf(e.getMessage())); } catch (Exception ignored) { }
                }
                cb(id, o);
            }).start();
        }

        @JavascriptInterface
        public void share(String text) {
            runOnUiThread(() -> {
                Intent i = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text);
                startActivity(Intent.createChooser(i, "Share"));
            });
        }

        // ---- On-device translation (Google ML Kit): free, no key, works offline once the model is downloaded ----
        private com.google.mlkit.nl.translate.Translator translator(String src, String tgt) {
            String a = "hi".equals(src) ? com.google.mlkit.nl.translate.TranslateLanguage.HINDI : com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH;
            String b = "hi".equals(tgt) ? com.google.mlkit.nl.translate.TranslateLanguage.HINDI : com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH;
            String k = a + ">" + b;
            com.google.mlkit.nl.translate.Translator t = translators.get(k);
            if (t == null) {
                t = com.google.mlkit.nl.translate.Translation.getClient(new com.google.mlkit.nl.translate.TranslatorOptions.Builder()
                        .setSourceLanguage(a).setTargetLanguage(b).build());
                translators.put(k, t);
            }
            return t;
        }

        /** Is the Hindi model already on the phone? */
        @JavascriptInterface
        public void trStatus(String id) {
            com.google.mlkit.common.model.RemoteModelManager.getInstance()
                    .isModelDownloaded(new com.google.mlkit.nl.translate.TranslateRemoteModel.Builder(com.google.mlkit.nl.translate.TranslateLanguage.HINDI).build())
                    .addOnCompleteListener(task -> {
                        JSONObject o = new JSONObject();
                        try { o.put("ready", task.isSuccessful() && Boolean.TRUE.equals(task.getResult())); } catch (Exception ignored) { }
                        cb(id, o);
                    });
        }

        /** One-time model download (about 30 MB). */
        @JavascriptInterface
        public void trDownload(String id, String src, String tgt) {
            translator(src, tgt).downloadModelIfNeeded().addOnCompleteListener(task -> {
                JSONObject o = new JSONObject();
                try { o.put("ok", task.isSuccessful()); if (!task.isSuccessful()) o.put("error", String.valueOf(task.getException())); } catch (Exception ignored) { }
                cb(id, o);
            });
        }

        /** English OCR from a bounded JPEG generated locally by the document reader. */
        @JavascriptInterface
        public void recognizeEnglish(String id, String b64) {
            new Thread(() -> {
                JSONObject o = new JSONObject();
                android.graphics.Bitmap bitmap = null;
                com.google.mlkit.vision.text.TextRecognizer reader = null;
                try {
                    if (b64 == null || b64.length() > 12000000) throw new IllegalArgumentException("image too large");
                    byte[] bytes = android.util.Base64.decode(b64, android.util.Base64.DEFAULT);
                    android.graphics.BitmapFactory.Options opts = new android.graphics.BitmapFactory.Options();
                    opts.inJustDecodeBounds = true;
                    android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
                    if (opts.outWidth <= 0 || opts.outHeight <= 0 || opts.outWidth > 3200 || opts.outHeight > 3200)
                        throw new IllegalArgumentException("invalid image dimensions");
                    bitmap = android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                    if (bitmap == null) throw new IllegalArgumentException("cannot decode image");
                    reader = com.google.mlkit.vision.text.TextRecognition.getClient(com.google.mlkit.vision.text.latin.TextRecognizerOptions.DEFAULT_OPTIONS);
                    com.google.mlkit.vision.text.Text result = com.google.android.gms.tasks.Tasks.await(
                        reader.process(com.google.mlkit.vision.common.InputImage.fromBitmap(bitmap, 0)), 60, java.util.concurrent.TimeUnit.SECONDS);
                    o.put("text", result.getText());
                } catch (Exception e) {
                    try { o.put("error", String.valueOf(e.getMessage())); } catch (Exception ignored) { }
                } finally {
                    if (reader != null) reader.close();
                    if (bitmap != null) bitmap.recycle();
                    cb(id, o);
                }
            }).start();
        }

        /** Translate one piece of text (the page sends it paragraph by paragraph). */
        @JavascriptInterface
        public void translate(String id, String src, String tgt, String text) {
            if (text == null || text.length() > 20000) { JSONObject o = new JSONObject(); try { o.put("error", "too long"); } catch (Exception ignored) { } cb(id, o); return; }
            com.google.mlkit.nl.translate.Translator t = translator(src, tgt);
            t.downloadModelIfNeeded().onSuccessTask(v -> t.translate(text)).addOnCompleteListener(task -> {
                JSONObject o = new JSONObject();
                try {
                    if (task.isSuccessful()) o.put("text", task.getResult());
                    else o.put("error", String.valueOf(task.getException() == null ? "failed" : task.getException().getMessage()));
                } catch (Exception ignored) { }
                cb(id, o);
            });
        }

        @JavascriptInterface
        public void clearCache() {
            File dir = new File(getFilesDir(), "data");
            File[] files = dir.listFiles();
            if (files != null) for (File f : files) f.delete();
        }
    }
}
