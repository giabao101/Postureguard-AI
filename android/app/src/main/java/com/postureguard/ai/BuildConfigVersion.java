package com.postureguard.ai;

import android.content.Context;
import android.content.pm.PackageManager;

/** Phiên bản app (versionName) — gắn vào User-Agent để trang biết đang chạy trong app Android. */
final class BuildConfigVersion {
    private BuildConfigVersion() {}

    static String name(Context c) {
        try {
            String v = c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
            return v == null ? "0" : v;
        } catch (PackageManager.NameNotFoundException e) {
            return "0";
        }
    }
}
