package com.taizhang.sim;

import android.content.Context;
import android.view.inputmethod.InputMethodManager;
import android.webkit.WebView;

import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** 搜索框先在点击事件中获得焦点，再让当前输入法显示键盘。录音只由输入法处理。 */
@CapacitorPlugin(name = "LedgerInput")
public class LedgerInputPlugin extends Plugin {
    @PluginMethod
    public void showKeyboard(PluginCall call) {
        WebView view = getBridge().getWebView();
        view.post(() -> {
            if (view.hasWindowFocus() && view.hasFocus()) {
                InputMethodManager keyboard = (InputMethodManager)
                    view.getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
                if (keyboard != null) keyboard.showSoftInput(view, 0);
            }
            call.resolve();
        });
    }
}
