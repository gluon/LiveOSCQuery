// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

// The set open in Ableton Live writes its own score, and the sketch writes back.
//
// Live needs LiveOSCQuery chosen as a control surface, and nothing else. Open
// this sketch, press Run. For Live on another computer, change ADDRESS.
//
// One band for each track, in its colour. Each of its values draws a line, from
// the right: the mixer, and every parameter of its devices. A line is bright
// while it moves. While a clip plays, its colour fills the band, and its sound
// is the brighter shape in the middle.
//
//   a dot on the right, dragged up or down     that value, in Live
//   a square on the right                      launches that clip
//   the song, at the top                       jumps to that locator
//   space                                      play, stop
//
// What is written from here is orange. The connection is in the tab LiveSet.

final String ADDRESS = "127.0.0.1";
final int PORT = 7120;

final int NIGHT = #0A0A0B, WHITE = #F0EFEC, GREY = #8D8C89, ORANGE = #F5A742;
final int NAMES = 118, TOP = 74, BOTTOM = 44, RIGHT = 262;      // the margins of the score
final int SPEED = 2;                                            // pixels a frame

LiveSet live;
PGraphics score;                                                // what is already written: it slides to the left
ArrayList<Track> shown;                                         // the tracks it was written for
HashMap<String, Float> drawn = new HashMap<String, Float>();    // where each line is, 0 to 1
HashMap<String, Integer> moved = new HashMap<String, Integer>(), written = new HashMap<String, Integer>();   // the frame of the last move
Parameter held, last;
boolean lastMine;
String lastAddress = "", lastValue = "";
int heard, rate, barBefore, sectionBefore = -1;
HashMap<String, Integer> slots = new HashMap<String, Integer>();
ArrayList<Label> labels = new ArrayList<Label>();               // the names of clips and locators, as they begin
PFont small, large;

class Label {
  String words;
  float x, y;
  int tint;

  Label(String words, float y, int tint) {
    this.words = words;
    this.y = y;
    this.tint = tint;
    x = width - RIGHT;
  }
}

void setup() {
  size(1280, 720);
  small = createFont("SansSerif", 13, true);
  large = createFont("SansSerif", 22, true);
  score = createGraphics(width - NAMES - RIGHT, height - TOP - BOTTOM);
  live = new LiveSet(ADDRESS, PORT);
}

void draw() {
  background(NIGHT);
  listen();
  if (live.tracks.size() == 0) {
    word("Waiting for Live at " + ADDRESS + ":" + PORT, NAMES, height / 2, GREY, large);
    return;
  }
  write();
  image(score, NAMES, TOP);
  labels();
  names();
  hands();
  song();
  foot();
}

/** All that moved in Live, or was written from here, since the last frame. */
void listen() {
  for (Change change = live.next(); change != null; change = live.next()) {
    heard++;
    Parameter parameter = live.parameters.get(change.address);
    if (change.mine) written.put(change.address, frameCount);
    if (parameter == null) continue;
    moved.put(change.address, frameCount);
    if (!change.mine) written.remove(change.address);
    last = parameter;
    lastMine = change.mine;
    lastAddress = change.address;
    lastValue = nf(live.number(change.address, 0), 0, 3);
  }
  if (frameCount % 60 == 0) {
    rate = heard;
    heard = 0;
  }
}

float band() {
  return (height - TOP - BOTTOM) / (float) live.tracks.size();
}

/** Where a value is in its range, 0 to 1. */
float place(Parameter parameter) {
  return constrain(map(live.number(parameter.address + "/value", parameter.low), parameter.low, parameter.high, 0, 1), 0, 1);
}

float level(float where, float band) {
  return band - 5 - where * (band - 10);
}

boolean recent(HashMap<String, Integer> when, String address, int frames) {
  Integer at = when.get(address);
  return at != null && frameCount - at < frames;
}

/** The new column of the score. */
void write() {
  float band = band();
  score.beginDraw();
  if (shown != live.tracks) {                                   // the set changed: what was written stays, the lines begin again
    shown = live.tracks;
    drawn.clear();
  }
  score.copy(SPEED, 0, score.width - SPEED, score.height, 0, 0, score.width - SPEED, score.height);
  score.noStroke();
  score.fill(NIGHT);
  score.rect(score.width - SPEED, 0, SPEED, score.height);
  int bar = floor(live.number("/live/current_song_time", 0) / max(1, live.number("/live/signature_numerator", 4)));
  for (int n = 0; n < shown.size(); n++) {
    Track track = shown.get(n);
    float y = n * band;
    int slot = (int) live.number(track.address + "/playing_slot_index", -1);
    for (Clip clip : track.clips) {
      if (clip.slot != slot) continue;
      float sound = constrain(live.number(track.address + "/output_meter_level", 0), 0, 1) * (band - 8);
      score.fill(clip.tint, 38);
      score.rect(score.width - SPEED, y + 2, SPEED, band - 4);
      score.fill(clip.tint, 110);
      score.rect(score.width - SPEED, y + (band - sound) / 2, SPEED, sound);
      if (slots.containsKey(track.address) && slots.get(track.address) != slot) labels.add(new Label(clip.name, TOP + y + 12, clip.tint));
    }
    slots.put(track.address, slot);
    for (Parameter parameter : track.parameters) {
      String address = parameter.address + "/value";
      float to = place(parameter), from = drawn.containsKey(address) ? drawn.get(address) : to;
      boolean fresh = recent(moved, address, 40), mine = recent(written, address, 90);
      if (parameter.steps && !fresh) continue;                  // a switch is only drawn when it moves
      score.stroke(mine ? ORANGE : fresh ? lerpColor(track.tint, WHITE, 0.45) : track.tint, mine || fresh ? 255 : 70);
      score.strokeWeight(mine || fresh ? 2 : 1);
      score.line(score.width - SPEED - 1, y + level(from, band), score.width - 1, y + level(to, band));
      drawn.put(address, to);
    }
    score.noStroke();
  }
  int section = section();
  if (section != sectionBefore && section >= 0) {
    score.fill(WHITE, 200);
    score.rect(score.width - 1, 0, 1, score.height);
    labels.add(new Label(live.locators.get(section).name, height - BOTTOM - 8, WHITE));
  } else if (bar != barBefore && live.number("/live/is_playing", 0) > 0) {
    score.fill(WHITE, 40);
    score.rect(score.width - 1, 0, 1, score.height);
  }
  sectionBefore = section;
  barBefore = bar;
  score.endDraw();
}

void labels() {
  clip(NAMES, TOP, score.width, score.height);
  textAlign(LEFT, CENTER);
  for (int n = labels.size() - 1; n >= 0; n--) {
    Label label = labels.get(n);
    label.x -= SPEED;
    word(label.words, label.x + 5, label.y, lerpColor(label.tint, WHITE, 0.6), small);
    if (label.x < NAMES - 200) labels.remove(n);
  }
  noClip();
}

/** The locator one is after, -1 before the first. */
int section() {
  float now = live.number("/live/current_song_time", 0);
  int n = live.locators.size() - 1;
  while (n >= 0 && live.locators.get(n).time > now + 0.001) n--;
  return n;
}

void names() {
  float band = band();
  textAlign(LEFT, CENTER);
  for (int n = 0; n < shown.size(); n++) {
    Track track = shown.get(n);
    float y = TOP + n * band;
    noStroke();
    fill(track.tint);
    rect(24, y + 2, 4, band - 4);
    word(cut(track.name, NAMES - 46), 38, y + band / 2, lerpColor(track.tint, WHITE, 0.35), small);
  }
}

float dotX(int n, int count) {
  return width - RIGHT + 12 + (count < 2 ? 0 : n * min(9, 128.0 / (count - 1)));
}

/** On the right of the score: one dot for each value, one square for each clip. */
void hands() {
  float band = band();
  for (int n = 0; n < shown.size(); n++) {
    Track track = shown.get(n);
    float y = TOP + n * band;
    noStroke();
    for (int i = 0; i < track.parameters.size(); i++) {
      Parameter parameter = track.parameters.get(i);
      String address = parameter.address + "/value";
      float x = dotX(i, track.parameters.size()), dot = y + level(place(parameter), band);
      boolean fresh = recent(moved, address, 40), mine = recent(written, address, 90) || parameter == held;
      fill(255, 14);
      rect(x - 1, y + 4, 2, band - 8);
      fill(mine ? ORANGE : fresh ? WHITE : track.tint);
      circle(x, dot, mine || fresh ? 9 : 6);
    }
    int slot = (int) live.number(track.address + "/playing_slot_index", -1);
    for (Clip clip : track.clips) {
      fill(clip.tint, clip.slot == slot ? 255 : 90);
      rect(clipX(clip.slot), y + band / 2 - 5, 10, 10);
    }
  }
}

float clipX(int slot) {
  return width - 108 + slot * 13;
}

float end() {
  float end = max(32, live.number("/live/last_event_time", 0));
  return live.locators.size() > 0 ? max(end, live.locators.get(live.locators.size() - 1).time + 8) : end;
}

void song() {
  float end = end(), wide = width - 48, now = live.number("/live/current_song_time", 0);
  noStroke();
  fill(#2B2B2C);
  rect(24, 40, wide, 14);
  for (int n = 0; n < live.locators.size(); n++) {
    Locator mark = live.locators.get(n);
    float stop = n + 1 < live.locators.size() ? live.locators.get(n + 1).time : end;
    float x = 24 + mark.time / end * wide, x2 = 24 + stop / end * wide;
    boolean here = n == section();
    fill(here ? WHITE : #55555A);
    rect(x, 40, x2 - x - 2, 14);
    textAlign(LEFT, BASELINE);
    word(cut(mark.name, x2 - x - 6), x, 32, here ? WHITE : GREY, small);
  }
  fill(#FF5A36);
  rect(24 + min(1, now / end) * wide - 1, 36, 3, 22);
}

void foot() {
  textAlign(LEFT, CENTER);
  float y = height - BOTTOM / 2;
  if (last != null) {
    int tint = lastMine ? ORANGE : WHITE;
    word((lastMine ? "to Live     " : "from Live   ") + last.track.name + ", " + last.name + "   " + lastValue, 24, y, tint, small);
    word(lastAddress, 470, y, GREY, small);
  }
  String state = live.connected ? live.parameters.size() + " values, " + rate + " changes a second" : "Live is closed";
  textFont(small);
  word(state, width - 24 - textWidth(state), y, GREY, small);
}

void word(String words, float x, float y, int tint, PFont font) {
  textFont(font);
  fill(tint);
  text(words, x, y);
}

String cut(String words, float wide) {
  textFont(small);
  while (words.length() > 0 && textWidth(words) > wide) words = words.substring(0, words.length() - 1);
  return words;
}

// --- the way back

void mousePressed() {
  if (live.tracks.size() == 0) return;
  if (mouseY < 60) {
    float beat = (mouseX - 24) / (float) (width - 48) * end();
    for (int n = live.locators.size() - 1; n >= 0; n--) {
      if (live.locators.get(n).time > beat) continue;
      live.write(live.locators.get(n).address + "/jump");
      return;
    }
    return;
  }
  int n = floor((mouseY - TOP) / band());
  if (n < 0 || n >= live.tracks.size()) return;
  Track track = live.tracks.get(n);
  if (mouseX > clipX(0) - 3) {
    for (Clip clip : track.clips) if (abs(mouseX - clipX(clip.slot) - 5) < 7) live.write(track.address + "/clip_slots/" + clip.slot + "/fire");
    return;
  }
  float near = 7;
  for (int i = 0; i < track.parameters.size(); i++) {
    float far = abs(mouseX - dotX(i, track.parameters.size()));
    if (far >= near) continue;
    near = far;
    held = track.parameters.get(i);
  }
  if (held != null) {
    live.write(held.address + "/begin_gesture");                // the whole move is one Undo in Live
    mouseDragged();
  }
}

void mouseDragged() {
  Parameter same = held == null ? null : live.parameters.get(held.address + "/value");      // the set may have been read again
  if (same == null) return;
  held = same;
  float band = band(), y = TOP + live.tracks.indexOf(held.track) * band;
  float value = map(constrain((y + band - 5 - mouseY) / (band - 10), 0, 1), 0, 1, held.low, held.high);
  if (held.steps) value = round(value);
  if (value != live.number(held.address + "/value", Float.NaN)) live.write(held.address + "/value", value);
}

void mouseReleased() {
  if (held != null) live.write(held.address + "/end_gesture");
  held = null;
}

void keyPressed() {
  if (key == ' ') live.write(live.number("/live/is_playing", 0) > 0 ? "/live/stop_playing" : "/live/start_playing");
}
