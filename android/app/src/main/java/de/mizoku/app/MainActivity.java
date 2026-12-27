package de.mizoku.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;

/**
 * MiZoku as an Android app: just a full-screen WebView that loads the embedded
 *   MiZoku.html (the same file as the browser version, copied in from mobile/
 *   automatically during the build).
 */
public class MainActivity extends Activity {

    /** Number by which we recognise the returning image. */
    private static final int ANFRAGE_DATEI = 4711;

    /** Number for the camera permission (built-in viewfinder in the game). */
    private static final int ANFRAGE_KAMERA = 4712;

    /** Is the page currently waiting for camera access? */
    private PermissionRequest offeneKameraAnfrage;

    private WebView webView;

    /** The page is waiting for a file - this is its return channel. As long as it is not
     * answered, the <input type="file"> stays blocked. */
    private ValueCallback<Uri[]> dateiRueckruf;

    /** Set while the camera is running: this is where it writes the image. */
    private Uri aufnahmeZiel;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        webView = new WebView(this);
        WebSettings einstellungen = webView.getSettings();
        // The game does not run without JavaScript
        einstellungen.setJavaScriptEnabled(true);
        // Enable localStorage - the game uses it for automatic saving
        einstellungen.setDomStorageEnabled(true);

        /* The photo import ("Your own puzzle" -> Camera/Gallery) uses an <input
           type="file">. On its own a WebView does NOTHING with it - there is no built-in
           file picker, the button would simply have no effect in the APK (it works in
           the browser). Only this WebChromeClient opens the way. */
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView sicht,
                                             ValueCallback<Uri[]> rueckruf,
                                             FileChooserParams parameter) {
                // Finish a request that is still open, otherwise it hangs forever
                if (dateiRueckruf != null) dateiRueckruf.onReceiveValue(null);
                dateiRueckruf = rueckruf;
                aufnahmeZiel = null;

                /* Two paths, just like in the game: the "Camera" button carries
                   capture="environment" (isCaptureEnabled), "Gallery" does not. */
                if (parameter.isCaptureEnabled() && starteKamera()) return true;
                try {
                    startActivityForResult(parameter.createIntent(), ANFRAGE_DATEI);
                    return true;
                } catch (ActivityNotFoundException fehler) {
                    // No file picker on this device: end the request cleanly, otherwise
                    // the button never accepts clicks again.
                    dateiRueckruf = null;
                    rueckruf.onReceiveValue(null);
                    return false;
                }
            }

            /* The game's built-in viewfinder accesses the camera through getUserMedia.
               That takes TWO approvals: the operating system's (a permission, requested
               here when needed) and the WebView's (this callback). If either is missing,
               the game falls back to the camera APP by itself. */
            @Override
            public void onPermissionRequest(PermissionRequest anfrage) {
                boolean willKamera = false;
                for (String art : anfrage.getResources()) {
                    if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(art)) willKamera = true;
                }
                if (!willKamera) {
                    anfrage.deny();          // The game never needs the microphone or anything like it
                    return;
                }
                if (checkSelfPermission(Manifest.permission.CAMERA)
                        == PackageManager.PERMISSION_GRANTED) {
                    anfrage.grant(new String[] { PermissionRequest.RESOURCE_VIDEO_CAPTURE });
                } else {
                    offeneKameraAnfrage = anfrage;
                    requestPermissions(new String[] { Manifest.permission.CAMERA },
                        ANFRAGE_KAMERA);
                }
            }
        });

        // Black background, so that nothing flashes white at startup
        webView.setBackgroundColor(0xFF0D0D0D);

        // Assets are always reachable, even with the stricter defaults of newer Android
        // versions (unlike other file:// paths)
        webView.loadUrl("file:///android_asset/MiZoku.html");

        setContentView(webView);
    }

    /**
     * Starts the camera app with a target address. Without one it would only return a
     *   tiny preview - useless for reading digits. Returns whether it worked (otherwise
     *   the caller falls back to the file picker, e.g. on a device without a camera).
     */
    private boolean starteKamera() {
        try {
            FotoProvider.datei(this).delete();      // throw away the old picture
            Uri ziel = FotoProvider.adresse(this);
            Intent absicht = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            absicht.putExtra(MediaStore.EXTRA_OUTPUT, ziel);
            // The camera app is a FOREIGN app and may not touch our file otherwise -
            // these two flags allow it exactly this one.
            absicht.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivityForResult(absicht, ANFRAGE_DATEI);
            aufnahmeZiel = ziel;
            return true;
        } catch (ActivityNotFoundException fehler) {
            aufnahmeZiel = null;
            return false;
        }
    }

    @Override
    public void onRequestPermissionsResult(int anfrage, String[] rechte, int[] ergebnisse) {
        if (anfrage != ANFRAGE_KAMERA) {
            super.onRequestPermissionsResult(anfrage, rechte, ergebnisse);
            return;
        }
        PermissionRequest offen = offeneKameraAnfrage;
        offeneKameraAnfrage = null;
        if (offen == null) return;
        if (ergebnisse.length > 0 && ergebnisse[0] == PackageManager.PERMISSION_GRANTED) {
            offen.grant(new String[] { PermissionRequest.RESOURCE_VIDEO_CAPTURE });
        } else {
            // Denied: the game notices the refusal and uses the camera APP
            offen.deny();
        }
    }

    @Override
    protected void onActivityResult(int anfrage, int ergebnis, Intent daten) {
        if (anfrage != ANFRAGE_DATEI) {
            super.onActivityResult(anfrage, ergebnis, daten);
            return;
        }
        ValueCallback<Uri[]> rueckruf = dateiRueckruf;
        Uri ziel = aufnahmeZiel;
        dateiRueckruf = null;
        aufnahmeZiel = null;
        if (rueckruf == null) return;

        Uri[] treffer = null;
        if (ergebnis == RESULT_OK) {
            if (daten != null && daten.getData() != null) {
                treffer = new Uri[] { daten.getData() };        // from the gallery
            } else if (ziel != null) {
                treffer = new Uri[] { ziel };                   // from the camera
            }
        }
        /* IMPORTANT even when cancelled: return null. Without an answer the WebView
           considers the file input busy, and the button stops responding until the app
           is restarted. */
        rueckruf.onReceiveValue(treffer);
    }
}
