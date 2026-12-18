package com.taizhang.sim;

import android.app.DownloadManager;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.View;
import android.webkit.DownloadListener;
import android.webkit.URLUtil;
import android.webkit.WebView;

import androidx.activity.OnBackPressedCallback;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(LedgerInputPlugin.class);
        super.onCreate(savedInstanceState);
        if (getBridge() == null || getBridge().getWebView() == null) return;
        WebView webView = getBridge().getWebView();
        // 全面屏平板的系统栏、刘海及输入法占用的区域由外层容器统一处理。
        if (Build.VERSION.SDK_INT >= 35) {
            View root = (View) webView.getParent();
            root.setBackgroundColor(0xFFFFFFFF);
            WindowCompat.getInsetsController(getWindow(), root).setAppearanceLightStatusBars(true);
            WindowCompat.getInsetsController(getWindow(), root).setAppearanceLightNavigationBars(true);
            ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
                int types = WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout()
                    | WindowInsetsCompat.Type.ime();
                Insets space = insets.getInsets(types);
                view.setPadding(space.left, space.top, space.right, space.bottom);
                return new WindowInsetsCompat.Builder(insets).setInsets(types, Insets.NONE).build();
            });
            ViewCompat.requestApplyInsets(root);
        }

        // 先从预览退回详情、从详情退回档案盒，处于总览时才交给系统退出。
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                webView.evaluateJavascript("!!(window.UI && UI.goBack && UI.goBack())", handled -> {
                    if ("true".equals(handled) || isFinishing() || isDestroyed()) return;
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                    setEnabled(true);
                });
            }
        });

        // APK 内点击「下载」链接（带 download 属性的 <a>）默认没有任何反应，
        // 这里挂上系统下载监听，真正把文件下载到设备（Android 10+ 存到公共下载目录，旧版本存应用目录）。
        try {
            getBridge().getWebView().setDownloadListener(new DownloadListener() {
                @Override
                public void onDownloadStart(String url, String userAgent, String contentDisposition, String mimetype, long contentLength) {
                    try {
                        String filename = URLUtil.guessFileName(url, contentDisposition, mimetype);
                        DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
                        req.setMimeType(mimetype);
                        req.addRequestHeader("User-Agent", userAgent);
                        req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                        req.setTitle(filename);
                        req.setDescription(filename);
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                            req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename);
                        } else {
                            req.setDestinationInExternalFilesDir(getApplicationContext(), Environment.DIRECTORY_DOWNLOADS, filename);
                        }
                        DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                        if (dm != null) dm.enqueue(req);
                    } catch (Exception ignored) {
                        // 兜底：下载失败时不再弹出空白页（保持当前页面）
                    }
                }
            });
        } catch (Exception ignored) {
            // WebView 尚未初始化时忽略
        }
    }
}
