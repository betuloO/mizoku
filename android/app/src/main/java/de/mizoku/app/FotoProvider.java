package de.mizoku.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * Tiny file provider for EXACTLY ONE file: the photo the camera app stores for the
 *   photo import.
 *
 * Why at all? Without a target address a camera app only returns a preview the size of a
 * stamp - useless for reading digits. So it has to be told where to write the full
 * image, and for that it needs a content:// address (a plain file path has been
 * forbidden since Android 7).
 *
 * The usual choice is the FileProvider from AndroidX. This app deliberately uses NO
 * third-party library at all, hence these few lines of our own: the file lives in the
 * app's own cache (no storage access, so still NO storage permission), and the provider
 * merely passes it on.
 */
public class FotoProvider extends ContentProvider {

    private static final String DATEINAME = "aufnahme.jpg";

    /** The file the camera writes to (in the app's cache). */
    public static File datei(Context zusammenhang) {
        return new File(zusammenhang.getCacheDir(), DATEINAME);
    }

    /** The address of that file. The authority depends on the applicationId, so that a
     * variant with its own applicationId has its own and both apps can stay installed
     * side by side. */
    public static Uri adresse(Context zusammenhang) {
        return Uri.parse("content://" + zusammenhang.getPackageName()
            + ".fotos/" + DATEINAME);
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri adresse, String modus)
            throws FileNotFoundException {
        Context zusammenhang = getContext();
        if (zusammenhang == null) throw new FileNotFoundException("kein Kontext");
        return ParcelFileDescriptor.open(datei(zusammenhang),
            ParcelFileDescriptor.MODE_READ_WRITE | ParcelFileDescriptor.MODE_CREATE);
    }

    @Override
    public String getType(Uri adresse) {
        return "image/jpeg";
    }

    /* From here on only mandatory stubs: this provider knows no tables, it passes on a
       single file. */

    @Override
    public Cursor query(Uri a, String[] b, String c, String[] d, String e) {
        return null;
    }

    @Override
    public Uri insert(Uri a, ContentValues b) {
        return null;
    }

    @Override
    public int delete(Uri a, String b, String[] c) {
        return 0;
    }

    @Override
    public int update(Uri a, ContentValues b, String c, String[] d) {
        return 0;
    }
}
