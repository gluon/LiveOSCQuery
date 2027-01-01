// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

// A simple board for the set open in Ableton Live: the song, the clips, the faders.
//
// Live needs LiveOSCQuery chosen as a control surface, and nothing else. Open
// this sketch, press Run. For Live on another computer, change ADDRESS.
//
//   the song, at the top   click or drag: Live goes there; click a name to go to that locator
//   a clip                 click it: it plays; again: the track stops. It fills as it plays
//   a fader                drag it
//   M, S                   mute, solo
//   space                  play, stop
//   wheel, or the arrows   the other tracks, when there are more than eight
//
// The connection is in the tab LiveSet: copy it beside any sketch of yours.

final String ADDRESS = "127.0.0.1";
final int PORT = 7120;

final int NIGHT = #1B1B1C, PANEL = #2A2A2B, LINE = #3A3A3C, WHITE = #F0EFEC, GREY = #9A9996, ORANGE = #F5A742, RED = #FF5A36;
final int EDGE = 20, SONG = 104, LANE = 15, CLIPS = 262, CLIP = 27, FADERS = 500, TALL = 150, COLUMNS = 8;

LiveSet live;
PFont small, large;
int first;                              // the track of the first column
Track held;                             // the one whose fader is dragged
boolean seeking;
HashMap<String, JSONArray> songs = new HashMap<String, JSONArray>();        // the clips of the arrangement, by their text

void setup() {
  size(1280, 720);
  small = createFont("SansSerif", 13, true);
  large = createFont("SansSerif", 20, true);
  live = new LiveSet(ADDRESS, PORT);
}

void draw() {
  background(NIGHT);
  if (live.tracks.size() == 0) {
    write(live.connected ? "No track in this set" : "Waiting for Live at " + ADDRESS + ":" + PORT, width / 2, height / 2, 600, CENTER, GREY, large);
    return;
  }
  first = constrain(first, 0, max(0, live.tracks.size() - COLUMNS));
  transport();
  song();
  for (int n = first; n < min(first + COLUMNS, live.tracks.size()); n++) column(live.tracks.get(n), EDGE + (n - first) * wide());
}

float wide() {
  return (width - 2 * EDGE) / (float) COLUMNS;
}

boolean on(String address) {
  return live.number(address, 0) > 0;
}

// --- play, tempo, position

void transport() {
  boolean playing = on("/live/is_playing");
  noStroke();
  fill(playing ? #6CCB7A : PANEL);
  rect(EDGE, 18, 96, 34);
  write(playing ? "Stop" : "Play", EDGE + 48, 35, 90, CENTER, playing ? NIGHT : WHITE, large);
  float beats = live.number("/live/current_song_time", 0), bar = max(1, live.number("/live/signature_numerator", 4));
  write(floor(beats / bar) + 1 + " . " + (floor(beats % bar) + 1), EDGE + 124, 35, 120, LEFT, WHITE, large);
  write(String.format(Locale.US, "%.1f bpm", live.number("/live/tempo", 120)), EDGE + 230, 35, 140, LEFT, GREY, large);
  if (on("/live/back_to_arranger")) {
    fill(ORANGE);
    rect(width - EDGE - 200, 18, 200, 34);
    write("Back to the arrangement", width - EDGE - 100, 35, 190, CENTER, NIGHT, small);
  }
  if (!live.connected) write("Live is closed", width / 2, 35, 200, CENTER, ORANGE, small);
}

// --- the song: one line for each track, its clips along the time

float end() {
  float end = max(32, live.number("/live/last_event_time", 0));
  return live.locators.size() > 0 ? max(end, live.locators.get(live.locators.size() - 1).time + 16) : end;
}

float at(float beats) {
  return EDGE + beats / end() * (width - 2 * EDGE);
}

void song() {
  noStroke();
  fill(PANEL);
  rect(EDGE, SONG, width - 2 * EDGE, LANE * COLUMNS + 2);
  boolean empty = true;
  for (int n = first; n < min(first + COLUMNS, live.tracks.size()); n++) {
    Track track = live.tracks.get(n);
    JSONArray clips = arrangement(track);
    if (clips.size() > 0) empty = false;
    for (int i = 0; i < clips.size(); i++) {
      JSONObject clip = clips.getJSONObject(i);
      float x = at(clip.getFloat("start_time")), x2 = at(clip.getFloat("end_time"));
      fill(0xff000000 | clip.getInt("color", track.tint), clip.getInt("muted", 0) > 0 ? 70 : 255);
      rect(x, SONG + 2 + (n - first) * LANE, max(1, x2 - x - 1), LANE - 2);
    }
  }
  if (empty) write("No clip in the arrangement", width / 2, SONG + LANE * COLUMNS / 2, 400, CENTER, GREY, small);
  for (int n = 0; n < live.locators.size(); n++) {
    Locator mark = live.locators.get(n);
    float x = at(mark.time), next = n + 1 < live.locators.size() ? at(live.locators.get(n + 1).time) : width - EDGE;
    fill(WHITE, 120);
    rect(x, SONG - 22, 1, LANE * COLUMNS + 24);
    write(mark.name, x + 5, SONG - 12, next - x - 8, LEFT, WHITE, small);
  }
  fill(RED);
  rect(at(live.number("/live/current_song_time", 0)) - 1, SONG - 4, 3, LANE * COLUMNS + 10);
}

JSONArray arrangement(Track track) {
  String text = live.text(track.address + "/arrangement");
  if (!songs.containsKey(text)) {
    if (songs.size() > 200) songs.clear();
    JSONObject all = text.length() == 0 ? null : parseJSONObject(text);
    songs.put(text, all == null ? new JSONArray() : all.getJSONArray("clips"));
  }
  return songs.get(text);
}

// --- a track: its name, its clips, its fader

void column(Track track, float x) {
  float wide = wide() - 8;
  noStroke();
  fill(track.tint);
  rect(x, CLIPS - 26, wide, 22);
  write(track.name, x + 7, CLIPS - 15, wide - 12, LEFT, NIGHT, small);

  int playing = (int) live.number(track.address + "/playing_slot_index", -1), next = (int) live.number(track.address + "/fired_slot_index", -1);
  for (int i = 0; i < live.SCENES; i++) {
    fill(PANEL);
    rect(x, CLIPS + i * CLIP, wide, CLIP - 3);
  }
  for (Clip clip : track.clips) {
    float y = CLIPS + clip.slot * CLIP;
    boolean plays = clip.slot == playing;
    fill(clip.tint, plays ? 110 : 60);
    rect(x, y, wide, CLIP - 3);
    if (plays) {                                                // how far it is
      fill(clip.tint);
      rect(x, y, wide * along(clip), CLIP - 3);
    }
    if (clip.slot == next && frameCount / 12 % 2 == 0) {        // it waits for its time
      noFill();
      stroke(WHITE);
      rect(x, y, wide - 1, CLIP - 4);
      noStroke();
    }
    write(clip.name, x + 7, y + 12, wide - 12, LEFT, WHITE, small);
  }

  boolean mute = on(track.address + "/mute"), solo = on(track.address + "/solo");
  float volume = live.number(track.address + "/mixer_device/volume/value", 0), sound = constrain(live.number(track.address + "/output_meter_level", 0), 0, 1);
  fill(PANEL);
  rect(x, FADERS, wide, TALL);
  fill(mute ? LINE : track.tint, 90);
  rect(x, FADERS + TALL * (1 - volume), wide, TALL * volume);
  fill(mute ? GREY : track.tint);
  rect(x, FADERS + TALL * (1 - sound), 14, TALL * sound);       // its sound
  fill(track == held ? ORANGE : WHITE);
  rect(x, constrain(FADERS + TALL * (1 - volume) - 2, FADERS, FADERS + TALL - 4), wide, 4);
  write(live.text(track.address + "/mixer_device/volume/value_text"), x + wide / 2, FADERS + TALL + 14, wide, CENTER, WHITE, small);

  fill(mute ? ORANGE : PANEL);
  rect(x, FADERS + TALL + 28, wide / 2 - 2, 24);
  write("M", x + wide / 4, FADERS + TALL + 40, 40, CENTER, mute ? NIGHT : GREY, small);
  fill(solo ? #5AA9E6 : PANEL);
  rect(x + wide / 2 + 2, FADERS + TALL + 28, wide / 2 - 2, 24);
  write("S", x + wide * 3 / 4, FADERS + TALL + 40, 40, CENTER, solo ? NIGHT : GREY, small);
}

/** How far a clip is, 0 to 1: in its loop when it has one. */
float along(Clip clip) {
  float now = live.number(clip.address + "/playing_position", 0), from = live.number(clip.address + "/loop_start", 0);
  float wide = on(clip.address + "/looping") ? live.number(clip.address + "/loop_end", from) - from : live.number(clip.address + "/length", 0);
  return wide > 0 ? constrain((now - from) / wide, 0, 1) : 0;
}

void write(String words, float x, float y, float wide, int align, int tint, PFont font) {
  textFont(font);
  while (words.length() > 1 && textWidth(words) > wide) words = words.substring(0, words.length() - 1);
  textAlign(align, CENTER);
  fill(tint);
  text(words, x, y);
}

// --- the hand

void mousePressed() {
  if (live.tracks.size() == 0) return;
  if (mouseY < 60) {
    if (mouseX < EDGE + 96) play();
    if (mouseX > width - EDGE - 200 && on("/live/back_to_arranger")) live.write("/live/back_to_arranger", false);
    return;
  }
  if (mouseY < SONG - 2) {
    for (int n = live.locators.size() - 1; n >= 0; n--) {
      if (mouseX < at(live.locators.get(n).time)) continue;
      live.write(live.locators.get(n).address + "/jump");
      return;
    }
    return;
  }
  if (mouseY < SONG + LANE * COLUMNS + 4) {
    seeking = true;
    mouseDragged();
    return;
  }
  int n = first + floor((mouseX - EDGE) / wide());
  if (mouseX < EDGE || n >= live.tracks.size()) return;
  Track track = live.tracks.get(n);
  int slot = floor((mouseY - CLIPS) / (float) CLIP);
  if (mouseY >= CLIPS && slot < live.SCENES) {
    if (slot == (int) live.number(track.address + "/playing_slot_index", -1)) live.write(track.address + "/stop_all_clips");
    else for (Clip clip : track.clips) if (clip.slot == slot) live.write(track.address + "/clip_slots/" + slot + "/fire");
  } else if (mouseY >= FADERS - 6 && mouseY <= FADERS + TALL + 6) {
    held = track;
    live.write(track.address + "/mixer_device/volume/begin_gesture");           // the whole move is one Undo in Live
    mouseDragged();
  } else if (mouseY > FADERS + TALL + 26) {
    String which = track.address + ((mouseX - EDGE) % wide() < wide() / 2 ? "/mute" : "/solo");
    live.write(which, !on(which));
  }
}

void mouseDragged() {
  if (seeking) live.write("/live/current_song_time", constrain((mouseX - EDGE) / (float) (width - 2 * EDGE), 0, 1) * end());
  if (held != null) live.write(held.address + "/mixer_device/volume/value", constrain(1 - (mouseY - FADERS) / (float) TALL, 0, 1));
}

void mouseReleased() {
  if (held != null) live.write(held.address + "/mixer_device/volume/end_gesture");
  held = null;
  seeking = false;
}

void mouseWheel(MouseEvent event) {
  first += event.getCount() > 0 ? 1 : -1;
}

void keyPressed() {
  if (key == ' ') play();
  if (keyCode == RIGHT) first++;
  if (keyCode == LEFT) first--;
}

void play() {
  live.write(on("/live/is_playing") ? "/live/stop_playing" : "/live/start_playing");
}
