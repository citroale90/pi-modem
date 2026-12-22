package org.pimodem.client;
import android.app.Activity;
import android.os.Bundle;
import android.content.Intent;
public final class Launch extends Activity {
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        startActivity(new Intent(this,Panel.class));
        finish();
    }
}
