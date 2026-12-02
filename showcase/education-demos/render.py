"""Render narrated teacher demos. Requires Pillow and FFmpeg with libflite."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import subprocess, sys

videos = {
 "bealach-user": ("Bealach", "Six Steps for Irish classrooms", "#80e3bb", [
 ("Plan a lesson", "Open Plan a lesson. Use a single learning goal, such as explaining how a character changes in a story."),
 ("Start", "Share the goal in plain language. Tell learners what success looks like before they begin."),
 ("Take it in", "Read a short extract aloud while learners follow the text. Highlight a line that shows the character changing."),
 ("Make sense", "Model how to link the character’s actions to evidence from the extract. Check that the example makes sense."),
 ("Have a go", "Give learners a clear first step. Ask them to choose a line and match it to an idea about the character."),
 ("Show it", "Learners can write, talk or use a storyboard. Ask everyone to explain the change using evidence."),
 ("Check and close", "Use the digital cards to check what landed and what still needs support. Save or print your plan.")]),
 "ilearn-user": ("iLearn", "Lesson Studio for Irish classrooms", "#a9c5ff", [
 ("Start with the learning goal", "Open iLearn Lesson Studio. Type or say what you want to teach. Here we’ll explain how a character changes in a story."),
 ("Choose a curriculum outcome", "Use the outcome picker. Choose your subject, learning outcome and year to connect the lesson to the Junior Cycle curriculum."),
 ("Generate the lesson", "Review the lesson canvas. It gives you a hook, an explanation, a worked example, practice, a quiz and a reflection."),
 ("Review the learning routes", "Check the choice board. For example, learners might explain the character’s change orally, in writing or by annotating a storyboard."),
 ("Check and save", "Review the resources and make sure each route meets the same goal. Save the finished lesson as HTML so you can reopen it later.")])
}

def run(*args):
 subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

def font(size, bold=False):
 name = "DejaVuSans-Bold" if bold else "DejaVuSans"
 return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{name}.ttf", size)

def wrap(draw, text, style, max_width):
 lines = [""]
 for word in text.split():
  trial = (lines[-1] + " " + word).strip()
  if lines[-1] and draw.textlength(trial, font=style) > max_width:
   lines.append(word)
  else:
   lines[-1] = trial
 return "\n".join(lines)

def render(slug, product, subtitle, accent, scenes):
 tmp = Path(slug)
 tmp.mkdir(exist_ok=True)
 segments = []
 for i, (title, narration) in enumerate(scenes):
  img = Image.new("RGB", (1280, 720), "#101b2a")
  d = ImageDraw.Draw(img)
  d.text((76, 62), product, font=font(43, True), fill=accent)
  d.text((77, 123), subtitle, font=font(24), fill="#cfdae9")
  d.text((976, 77), "AUTISM & ME", font=font(26, True), fill="white")
  d.rounded_rectangle((76, 194, 1204, 612), radius=27, fill="#192b3f")
  d.text((122, 240), title, font=font(53, True), fill="white")
  style = font(36)
  d.multiline_text((124, 345), wrap(d, narration, style, 1000), font=style, fill="#edf3fb", spacing=19)
  for step in range(len(scenes)):
   left = 77 + step * 70
   d.rounded_rectangle((left, 658, left+56, 665), radius=4, fill=accent if step <= i else "#3c5068")
  d.text((869, 649), f"Illustrated walkthrough  /  {i+1} of {len(scenes)}", font=font(19), fill="#cfdae9")
  still = tmp / f"{i}.png"
  img.save(still)
  script = tmp / f"{i}.txt"
  script.write_text(narration.replace("’", "'"))
  audio = tmp / f"{i}.wav"
  run("ffmpeg", "-y", "-f", "lavfi", "-i", f"flite=textfile={script}:voice=slt", "-af", "adelay=450,apad=pad_dur=1.5", str(audio))
  segment = tmp / f"{i}.mp4"
  run("ffmpeg", "-y", "-loop", "1", "-framerate", "24", "-i", str(still), "-i", str(audio), "-shortest", "-vf", "format=yuv420p", "-c:v", "libx264", "-tune", "stillimage", "-preset", "ultrafast", "-c:a", "aac", str(segment))
  segments.append(f"file '{segment.name}'")
 listing = tmp / "segments.txt"
 listing.write_text("\n".join(segments))
 run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", slug+".mp4")

if __name__ == "__main__":
 for slug in sys.argv[1:] or videos:
  render(slug, *videos[slug])
