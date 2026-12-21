package lavalink.server.player;

import com.sedmelluq.discord.lavaplayer.player.AudioPlayerManager;
import com.sedmelluq.discord.lavaplayer.tools.io.MessageInput;
import java.io.*;
import java.util.Base64;
import java.util.concurrent.TimeUnit;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

// Keep Discord voice, queue and volume in discord.py. Exchange length-prefixed
// Opus packets with the local process, never a remote user-provided media URL.
@RestController
public class VoiceBridge {
    private final AudioPlayerManager manager;
    public VoiceBridge(AudioPlayerManager manager) { this.manager = manager; }

    @PostMapping(value="/v4/voice-frames", produces="application/octet-stream")
    public StreamingResponseBody frames(@RequestBody String encoded) throws Exception {
        var input = new MessageInput(new ByteArrayInputStream(Base64.getDecoder().decode(encoded)));
        var track = manager.decodeTrack(input).decodedTrack;
        if (track == null || track.getInfo().isStream || track.getDuration() > 600000)
            throw new IllegalArgumentException();
        return output -> {
            var player = manager.createPlayer();
            try {
                player.playTrack(track);
                var out = new DataOutputStream(output);
                for (int i = 0; i < 30000; i++) {
                    var frame = player.provide(10,TimeUnit.SECONDS);
                    if (frame == null) break;
                    byte[] data = frame.getData();
                    out.writeShort(data.length);
                    out.write(data);
                    out.flush();
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            } catch (java.util.concurrent.TimeoutException e) {
                throw new IOException(e);
            } finally {
                player.destroy();
            }
        };
    }
}
