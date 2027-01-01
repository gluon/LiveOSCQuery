// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

// The set open in Ableton Live, through LiveOSCQuery. Nothing to install: copy
// this file beside any sketch of yours.
//
//   LiveSet live = new LiveSet("127.0.0.1", 7120);     // the computer that runs Live
//   live.tracks                                        // each with its name, colour and clips
//   live.locators                                      // in the order of the song
//   live.number("/live/tempo", 120)                    // the last value heard, 120 before there is one
//   live.write("/live/tempo", 124.0)                   // any address of LiveOSCQuery
//   live.write("/live/scenes/0/fire")                  // one that is only triggered
//
// It connects by itself, again when Live is closed and opened, and reads the set
// again when a track, a clip or a locator comes, goes or is renamed. To follow
// something else, add it to one of the three lists below.

final String[] OF_SONG = {"current_song_time", "is_playing", "tempo", "signature_numerator", "last_event_time", "back_to_arranger"};
final String[] OF_TRACK = {"mute", "solo", "playing_slot_index", "fired_slot_index", "output_meter_level", "arrangement",
  "mixer_device/volume/value", "mixer_device/volume/value_text"};
final String[] OF_CLIP = {"playing_position", "loop_start", "loop_end", "length", "looping"};

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.WebSocket;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;

class Clip {
  String address, name;
  int slot, tint;            // slot: its place in the track, 0 for the first
}

class Track {
  String address, name;
  int tint;
  ArrayList<Clip> clips = new ArrayList<Clip>();
}

class Locator {
  String address, name;
  float time;                // in beats
}

class LiveSet implements WebSocket.Listener {
  final int TRACKS = 32, SCENES = 8, LOCATORS = 64;     // at most: raise them for a larger set

  volatile ArrayList<Track> tracks = new ArrayList<Track>();
  volatile ArrayList<Locator> locators = new ArrayList<Locator>();
  volatile boolean connected;

  private final String host;
  private final int port;
  private final ConcurrentHashMap<String, Object> values = new ConcurrentHashMap<String, Object>();
  private final ConcurrentHashMap<String, Long> written = new ConcurrentHashMap<String, Long>();
  private final HashSet<String> told = new HashSet<String>();         // what Live told since a question: newer than its answer
  private final LinkedBlockingQueue<Object> inbox = new LinkedBlockingQueue<Object>();      // String, byte[], or "" once closed
  private final StringBuilder text = new StringBuilder();
  private final java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream();
  private CompletableFuture<WebSocket> sending;
  private HashSet<String> listened = new HashSet<String>();
  private boolean stale;
  private long quiet;

  LiveSet(String host, int port) {
    this.host = host;
    this.port = port;
    Thread thread = new Thread(new Runnable() {
      public void run() {
        live();
      }
    });
    thread.setDaemon(true);
    thread.start();
  }

  Object get(String address) {
    return values.get(address);
  }

  float number(String address, float otherwise) {
    Object value = values.get(address);
    return value instanceof Number ? ((Number) value).floatValue() : value instanceof Boolean ? ((Boolean) value ? 1 : 0) : otherwise;
  }

  String text(String address) {
    Object value = values.get(address);
    return value == null ? "" : value.toString();
  }

  void write(String address) {
    write(address, null);
  }

  /** A float, an int, a boolean or a String; null for an address that is only triggered. */
  void write(String address, Object value) {
    if (!connected) return;
    if (value instanceof Double) value = ((Double) value).floatValue();
    send(message(address, value));
    if (value != null) {                                // LiveOSCQuery does not send one's own writes back
      values.put(address, value);
      written.put(address, System.currentTimeMillis());
    }
  }

  // --- the connection, in its own thread

  private void live() {
    while (true) {
      try {
        inbox.clear();
        text.setLength(0);
        bytes.reset();
        listened = new HashSet<String>();
        WebSocket socket = HttpClient.newHttpClient().newWebSocketBuilder().connectTimeout(java.time.Duration.ofSeconds(3))
          .buildAsync(URI.create("ws://" + host + ":" + port + "/"), this).get(5, TimeUnit.SECONDS);
        synchronized (this) {
          sending = CompletableFuture.completedFuture(socket);
        }
        stale = true;
        quiet = 0;
        while (true) {
          if (stale && System.currentTimeMillis() - quiet > 80) {
            stale = false;
            read();
            connected = true;
          }
          hear(inbox.poll(40, TimeUnit.MILLISECONDS));
        }
      }
      catch (Exception e) {                             // Live is closed, or still reading its set: again
        connected = false;
      }
      delay(1000);
    }
  }

  private synchronized void send(final Object data) {
    sending = sending.thenCompose(new java.util.function.Function<WebSocket, CompletionStage<WebSocket>>() {
      public CompletionStage<WebSocket> apply(WebSocket socket) {
        return data instanceof String ? socket.sendText((String) data, true) : socket.sendBinary((ByteBuffer) data, true);
      }
    });
  }

  public CompletionStage<?> onText(WebSocket socket, CharSequence part, boolean last) {
    text.append(part);
    if (last) {
      inbox.add(text.toString());
      text.setLength(0);
    }
    socket.request(1);
    return null;
  }

  public CompletionStage<?> onBinary(WebSocket socket, ByteBuffer part, boolean last) {
    byte[] data = new byte[part.remaining()];
    part.get(data);
    bytes.write(data, 0, data.length);
    if (last) {
      inbox.add(bytes.toByteArray());
      bytes.reset();
    }
    socket.request(1);
    return null;
  }

  public CompletionStage<?> onClose(WebSocket socket, int code, String reason) {
    inbox.add("");
    return null;
  }

  public void onError(WebSocket socket, Throwable error) {
    inbox.add("");
  }

  /** One message: gives back an answer, keeps what Live tells. */
  private JSONObject hear(Object got) {
    if (got == null) return null;
    if (got.equals("")) throw new RuntimeException("closed");
    if (got instanceof byte[]) {
      packet(ByteBuffer.wrap((byte[]) got));
      return null;
    }
    JSONObject node = parseJSONObject((String) got);
    if (node == null) return null;
    if (!node.hasKey("COMMAND")) {                      // a text, such as "-6.0 dB", comes this way
      keep(node.getString("FULL_PATH", ""), leaf(node));
      return node;
    }
    if (node.getString("COMMAND").startsWith("PATH_")) again();
    return null;
  }

  private void again() {
    stale = true;
    quiet = System.currentTimeMillis();
  }

  // --- reading the set

  /** What LiveOSCQuery answers for each address. Those it does not have are not in it. */
  private HashMap<String, JSONObject> ask(ArrayList<String> addresses, String what) throws Exception {
    HashMap<String, JSONObject> answers = new HashMap<String, JSONObject>();
    for (int at = 0; at < addresses.size(); at += 200) {
      for (String address : addresses.subList(at, min(at + 200, addresses.size()))) send(address + "?" + what + "&FULL_PATH");
      send("/?ACCESS&FULL_PATH");                       // asked last: its answer says that no other one will come
      while (true) {
        Object got = inbox.poll(10, TimeUnit.SECONDS);
        if (got == null) throw new RuntimeException("no answer");
        JSONObject node = hear(got);
        if (node == null) continue;
        String path = node.getString("FULL_PATH", "");
        if (path.equals("/")) break;
        answers.put(path, node);
      }
    }
    return answers;
  }

  private Object leaf(JSONObject node) {
    if (node == null || node.isNull("VALUE") || node.getJSONArray("VALUE").size() == 0) return null;
    Object value = node.getJSONArray("VALUE").get(0);
    return value instanceof Double ? (Object) ((Double) value).floatValue() : value instanceof Long ? (Object) ((Long) value).intValue() : value;
  }

  private String words(JSONObject node) {
    Object value = leaf(node);
    return value == null ? "" : value.toString();
  }

  private int tint(JSONObject node, int otherwise) {
    Object value = leaf(node);
    return value instanceof Number ? 0xff000000 | ((Number) value).intValue() : otherwise;
  }

  private void read() throws Exception {
    told.clear();
    ArrayList<String> places = new ArrayList<String>(), slots = new ArrayList<String>(), rest = new ArrayList<String>();
    for (int i = 0; i < TRACKS; i++) places.add("/live/tracks/" + i);
    HashMap<String, JSONObject> got = ask(under(places, "name", "color"), "VALUE");
    ArrayList<Track> found = new ArrayList<Track>();
    for (String place : places) {
      if (!got.containsKey(place + "/name")) continue;
      Track track = new Track();
      track.address = place;
      track.name = words(got.get(place + "/name"));
      track.tint = tint(got.get(place + "/color"), 0xff8d8c89);
      found.add(track);
      for (int i = 0; i < SCENES; i++) slots.add(place + "/clip_slots/" + i + "/clip");
      for (String name : OF_TRACK) rest.add(place + "/" + name);
    }
    got.putAll(ask(under(slots, "name", "color"), "VALUE"));
    for (Track track : found) {
      for (int i = 0; i < SCENES; i++) {
        String at = track.address + "/clip_slots/" + i + "/clip";
        if (!got.containsKey(at + "/name")) continue;
        Clip clip = new Clip();
        clip.address = at;
        clip.slot = i;
        clip.name = words(got.get(at + "/name"));
        clip.tint = tint(got.get(at + "/color"), track.tint);
        track.clips.add(clip);
        for (String name : OF_CLIP) rest.add(at + "/" + name);
      }
    }
    for (String name : OF_SONG) rest.add("/live/" + name);
    ArrayList<String> cues = new ArrayList<String>();
    for (int i = 0; i < LOCATORS; i++) cues.add("/live/cue_points/" + i);
    got.putAll(ask(under(cues, "name", "time"), "VALUE"));
    ArrayList<Locator> marks = new ArrayList<Locator>();
    for (String at : cues) {
      if (!(leaf(got.get(at + "/time")) instanceof Number)) continue;
      Locator mark = new Locator();
      mark.address = at;
      mark.name = words(got.get(at + "/name"));
      mark.time = ((Number) leaf(got.get(at + "/time"))).floatValue();
      int n = marks.size();                             // Live gives them in the order they were made
      while (n > 0 && marks.get(n - 1).time > mark.time) n--;
      marks.add(n, mark);
    }
    HashMap<String, JSONObject> leaves = ask(rest, "VALUE");
    for (Map.Entry<String, JSONObject> one : leaves.entrySet()) keep(one.getKey(), leaf(one.getValue()));
    for (Map.Entry<String, JSONObject> one : got.entrySet()) keep(one.getKey(), leaf(one.getValue()));
    tracks = found;
    locators = marks;
    HashSet<String> follow = new HashSet<String>(got.keySet());
    follow.addAll(leaves.keySet());
    for (String address : listened) if (!follow.contains(address)) send("{\"COMMAND\":\"IGNORE\",\"DATA\":\"" + address + "\"}");
    for (String address : follow) send("{\"COMMAND\":\"LISTEN\",\"DATA\":\"" + address + "\"}");       // said again: an address may be another thing now
    ArrayList<String> fresh = new ArrayList<String>();
    for (String address : follow) if (!listened.contains(address)) fresh.add(address);
    listened = follow;
    told.clear();                                       // the new ones, once more: they may have moved before they were listened to
    for (Map.Entry<String, JSONObject> one : ask(fresh, "VALUE").entrySet()) keep(one.getKey(), leaf(one.getValue()));
  }

  /** What a reading says of a value, unless Live told it or it was written from here meanwhile. */
  private void keep(String address, Object value) {
    Long when = written.get(address);
    if (value != null && !told.contains(address) && (when == null || System.currentTimeMillis() - when > 1000)) values.put(address, value);
  }

  private ArrayList<String> under(ArrayList<String> places, String... names) {
    ArrayList<String> addresses = new ArrayList<String>();
    for (String place : places) for (String name : names) addresses.add(place + "/" + name);
    return addresses;
  }

  // --- OSC

  private void packet(ByteBuffer data) {
    if (data.remaining() > 16 && data.get(data.position()) == '#') {          // a bundle
      data.position(data.position() + 16);
      while (data.remaining() >= 4) {
        int size = data.getInt();
        ByteBuffer one = data.slice();
        one.limit(size);
        packet(one);
        data.position(data.position() + size);
      }
      return;
    }
    String address = string(data), tags = string(data);
    char tag = tags.length() > 1 ? tags.charAt(1) : 'I';
    Object value = tag == 'f' ? (Object) data.getFloat() : tag == 'i' ? (Object) data.getInt() : tag == 'd' ? (Object) (float) data.getDouble()
      : tag == 's' ? (Object) string(data) : tag == 'T' ? (Object) true : tag == 'F' ? (Object) false : null;
    if (value == null) return;
    Object before = values.put(address, value);
    told.add(address);
    String name = address.substring(address.lastIndexOf('/') + 1);
    if ((name.equals("name") || name.equals("color") || name.equals("time")) && !value.equals(before)) again();
  }

  private String string(ByteBuffer data) {
    int start = data.position(), end = start;
    while (data.get(end) != 0) end++;
    byte[] letters = new byte[end - start];
    data.get(letters);
    data.position(min(data.limit(), start + (end - start) / 4 * 4 + 4));
    return new String(letters, StandardCharsets.UTF_8);
  }

  private ByteBuffer message(String address, Object value) {
    byte[] words = value instanceof String ? padded((String) value) : new byte[0];
    byte[] to = padded(address);
    ByteBuffer data = ByteBuffer.allocate(to.length + 8 + words.length);
    data.put(to);
    data.put(padded(value == null ? ",I" : value instanceof Float ? ",f" : value instanceof Integer ? ",i" : value instanceof String ? ",s"
      : (Boolean) value ? ",T" : ",F"));
    if (value instanceof Float) data.putFloat((Float) value);
    if (value instanceof Integer) data.putInt((Integer) value);
    data.put(words);
    data.flip();
    return data;
  }

  private byte[] padded(String word) {
    byte[] letters = word.getBytes(StandardCharsets.UTF_8);
    return Arrays.copyOf(letters, letters.length / 4 * 4 + 4);
  }
}
