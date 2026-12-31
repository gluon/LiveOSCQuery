// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

// The set open in Ableton Live, through LiveOSCQuery. Nothing to install: copy
// this file beside any sketch of yours.
//
//   LiveSet live = new LiveSet("127.0.0.1", 7120);     // the computer that runs Live
//   live.tracks                                        // each with its name, colour, clips and parameters
//   live.get("/live/tempo")                            // the last value heard
//   live.write("/live/tempo", 124.0)                   // any address of LiveOSCQuery
//   live.write("/live/scenes/0/fire")                  // one that is only triggered
//   for (Change c = live.next(); c != null; c = live.next()) ...      // all that moved since the last frame
//
// It connects by itself, again when Live is closed and opened, and reads the set
// again when a track, a device, a clip or a locator comes, goes or is renamed.

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.WebSocket;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;

class Parameter {
  String address, name;      // address: of the object, its value is at address + "/value"
  float low, high;
  boolean steps;             // whole values only: a switch, a menu
  Track track;
}

class Clip {
  String address, name;
  int slot, tint;
}

class Track {
  String address, name;
  int tint;
  ArrayList<Parameter> parameters = new ArrayList<Parameter>();     // the mixer first, then each device
  ArrayList<Clip> clips = new ArrayList<Clip>();
}

class Locator {
  String address, name;
  float time;                // in beats
}

class Change {
  String address;
  Object value;              // Float, Integer, Boolean or String; null when it was only triggered
  boolean mine;              // written from here, not in Live
}

class LiveSet implements WebSocket.Listener {
  final int TRACKS = 32, DEVICES = 8, PARAMETERS = 64, SCENES = 8, LOCATORS = 64;     // at most: raise them for a larger set

  volatile ArrayList<Track> tracks = new ArrayList<Track>();
  volatile ArrayList<Locator> locators = new ArrayList<Locator>();                    // in the order of the song
  volatile HashMap<String, Parameter> parameters = new HashMap<String, Parameter>();  // by the address of their value
  volatile boolean connected;

  private final String host;
  private final int port;
  private final ConcurrentHashMap<String, Object> values = new ConcurrentHashMap<String, Object>();
  private final ConcurrentHashMap<String, Long> written = new ConcurrentHashMap<String, Long>();
  private final ConcurrentLinkedQueue<Change> changes = new ConcurrentLinkedQueue<Change>();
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

  /** The next thing that moved, null when there is none left. */
  Change next() {
    return changes.poll();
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
    changed(address, value, true);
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
    if (!node.hasKey("COMMAND")) return node;
    if (node.getString("COMMAND").startsWith("PATH_")) again();
    return null;
  }

  private void again() {
    stale = true;
    quiet = System.currentTimeMillis();
  }

  private void changed(String address, Object value, boolean mine) {
    Change change = new Change();
    change.address = address;
    change.value = value;
    change.mine = mine;
    changes.add(change);
    while (changes.size() > 20000) changes.poll();      // a sketch that does not read them
  }

  // --- reading the set

  /** What LiveOSCQuery answers for each address, asked with VALUE or VALUE&RANGE. Those it does not have are not in it. */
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
    ArrayList<String> places = new ArrayList<String>();
    for (int i = 0; i < TRACKS; i++) places.add("/live/tracks/" + i);
    for (int i = 0; i < 12; i++) places.add("/live/return_tracks/" + i);
    places.add("/live/master_track");
    HashMap<String, JSONObject> got = ask(under(places, "/name", "/color"), "VALUE");
    ArrayList<Track> found = new ArrayList<Track>();
    ArrayList<String> more = new ArrayList<String>(), ranged = new ArrayList<String>();
    HashSet<String> follow = new HashSet<String>();
    for (String place : places) {
      if (!got.containsKey(place + "/name")) continue;
      Track track = new Track();
      track.address = place;
      track.name = words(got.get(place + "/name"));
      track.tint = tint(got.get(place + "/color"), 0xff8d8c89);
      found.add(track);
      for (String name : new String[] {"mute", "solo", "arm", "playing_slot_index", "output_meter_level"}) more.add(place + "/" + name);
      for (int i = 0; i < SCENES; i++) {
        more.add(place + "/clip_slots/" + i + "/clip/name");
        more.add(place + "/clip_slots/" + i + "/clip/color");
      }
      for (int i = 0; i < DEVICES; i++) more.add(place + "/devices/" + i + "/name");
      ranged.add(place + "/mixer_device/volume/value");
      ranged.add(place + "/mixer_device/panning/value");
      for (int i = 0; i < 12; i++) ranged.add(place + "/mixer_device/sends/" + i + "/value");
    }
    for (String name : new String[] {"current_song_time", "is_playing", "tempo", "signature_numerator", "last_event_time"}) more.add("/live/" + name);
    for (int i = 0; i < LOCATORS; i++) {
      more.add("/live/cue_points/" + i + "/name");
      more.add("/live/cue_points/" + i + "/time");
    }
    HashMap<String, JSONObject> leaves = ask(more, "VALUE");
    for (Track track : found) {
      for (int i = 0; i < DEVICES; i++) {
        String device = track.address + "/devices/" + i;
        if (leaves.containsKey(device + "/name")) for (int n = 0; n < PARAMETERS; n++) ranged.add(device + "/parameters/" + n + "/value");
      }
    }
    HashMap<String, JSONObject> valued = ask(ranged, "VALUE&RANGE");
    ArrayList<String> named = new ArrayList<String>();
    for (String address : ranged) if (valued.containsKey(address)) named.add(address.substring(0, address.length() - 6));
    HashMap<String, JSONObject> about = ask(under(named, "/name", "/is_quantized"), "VALUE");

    HashMap<String, Parameter> all = new HashMap<String, Parameter>();
    for (Track track : found) {
      follow.add(track.address + "/name");
      follow.add(track.address + "/color");
      for (int i = 0; i < SCENES; i++) {
        String at = track.address + "/clip_slots/" + i + "/clip";
        if (!leaves.containsKey(at + "/name")) continue;
        Clip clip = new Clip();
        clip.address = at;
        clip.slot = i;
        clip.name = words(leaves.get(at + "/name"));
        clip.tint = tint(leaves.get(at + "/color"), track.tint);
        track.clips.add(clip);
      }
      for (String at : named) {
        JSONObject node = valued.get(at + "/value");
        if (!at.startsWith(track.address + "/") || node.isNull("RANGE")) continue;
        JSONObject range = node.getJSONArray("RANGE").getJSONObject(0);
        if (range == null || range.isNull("MIN") || range.isNull("MAX") || range.getFloat("MAX") <= range.getFloat("MIN")) continue;
        Parameter parameter = new Parameter();
        parameter.address = at;
        parameter.name = words(about.get(at + "/name"));
        parameter.low = range.getFloat("MIN");
        parameter.high = range.getFloat("MAX");
        parameter.steps = "true".equals(words(about.get(at + "/is_quantized"))) || "1".equals(words(about.get(at + "/is_quantized")));
        parameter.track = track;
        track.parameters.add(parameter);
        all.put(at + "/value", parameter);
      }
    }
    ArrayList<Locator> marks = new ArrayList<Locator>();
    for (int i = 0; i < LOCATORS; i++) {
      String at = "/live/cue_points/" + i;
      if (!(leaf(leaves.get(at + "/time")) instanceof Number)) continue;
      Locator mark = new Locator();
      mark.address = at;
      mark.name = words(leaves.get(at + "/name"));
      mark.time = ((Number) leaf(leaves.get(at + "/time"))).floatValue();
      int n = marks.size();                             // Live gives them in the order they were made
      while (n > 0 && marks.get(n - 1).time > mark.time) n--;
      marks.add(n, mark);
    }
    follow.addAll(leaves.keySet());
    follow.addAll(all.keySet());
    for (Map.Entry<String, JSONObject> one : leaves.entrySet()) keep(one.getKey(), leaf(one.getValue()));
    for (String address : all.keySet()) keep(address, leaf(valued.get(address)));
    tracks = found;
    parameters = all;
    locators = marks;
    for (String address : listened) if (!follow.contains(address)) send("{\"COMMAND\":\"IGNORE\",\"DATA\":\"" + address + "\"}");
    for (String address : follow) send("{\"COMMAND\":\"LISTEN\",\"DATA\":\"" + address + "\"}");       // said again: an address may be another thing now
    listened = follow;
  }

  /** What a reading says of a value, unless it was written from here meanwhile. */
  private void keep(String address, Object value) {
    Long when = written.get(address);
    if (value != null && (when == null || System.currentTimeMillis() - when > 1000)) values.put(address, value);
  }

  private ArrayList<String> under(ArrayList<String> places, String... names) {
    ArrayList<String> addresses = new ArrayList<String>();
    for (String place : places) for (String name : names) addresses.add(place + name);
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
    changed(address, value, false);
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
