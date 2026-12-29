import android.os.UpdateEngine;
import android.os.UpdateEngineCallback;
import java.util.concurrent.CountDownLatch;

/**
 * Asks the update engine for a package as a page in Settings would do it: with its address on the Internet, in the
 * rights of Settings. The arguments are the address, the size and the headers of the package.
 */
public class Page {
    private static final String[] STEPS = {"idle", "checking", "available", "downloading", "verifying", "finalizing",
            "restart needed", "error", "rolling back", "disabled", "permission", "cleaning up"};

    public static void main(String[] arguments) throws Exception {
        CountDownLatch over = new CountDownLatch(1);
        int[] shown = {-1, -1, -1};
        UpdateEngine engine = new UpdateEngine();
        boolean bound = engine.bind(new UpdateEngineCallback() {
            @Override public void onStatusUpdate(int status, float percent) {
                int fifth = (int) (percent * 5);
                if (status != shown[1] || fifth != shown[2]) {
                    System.out.println("page: " + STEPS[status] + " " + fifth * 20 + " %");
                    shown[1] = status;
                    shown[2] = fifth;
                }
            }

            @Override public void onPayloadApplicationComplete(int code) {
                shown[0] = code;
                over.countDown();
            }
        });
        System.out.println("page: the engine answers: " + bound);
        String[] headers = new String[arguments.length - 2];
        System.arraycopy(arguments, 2, headers, 0, headers.length);
        engine.applyPayload(arguments[0], 0, Long.parseLong(arguments[1]), headers);
        over.await();
        System.out.println("page: the engine is done, code " + shown[0]);
        System.exit(shown[0]);
    }
}
