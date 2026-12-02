"""Render a captioned iLearn Lesson Studio walkthrough with Pillow and FFmpeg."""
from pathlib import Path
from PIL import Image, ImageDraw
from render import font, wrap, run

SCENES = [
    ("Choose a learning outcome", "Use the outcome picker. Choose Junior Cycle English, select a reading outcome and set the year to Second Year."),
    ("Generate the lesson", "Enter a lesson focus, then select Generate lesson. The canvas opens with a hook, a worked example and a practice task."),
    ("Review the UDL choices", "Open the choice board. Students can write, explain aloud or make a storyboard. Each route asks for the same evidence."),
    ("Save the lesson", "Review the lesson, then save it as an HTML file. You can reopen the saved lesson later."),
]
ROOT = Path("ilearn-teacher-demo")
ACCENT = "#294e9b"
INK = "#162c50"

def screen(index, active):
    title, narration = SCENES[index]
    img = Image.new("RGB", (1280, 720), "#e8edf7")
    draw = ImageDraw.Draw(img)

    def box(x, y, w, h, fill="white", radius=12):
        draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=fill)

    def text(x, y, value, size=22, color=INK, bold=False):
        draw.text((x, y), value, font=font(size, bold), fill=color)

    def button(x, y, w, value, selected):
        box(x, y, w, 46, ACCENT if selected else "#dce6fa")
        text(x + 15, y + 11, value, 19, "white" if selected else INK, True)
        if selected:
            draw.polygon([(x+w-30,y+28),(x+w-29,y+55),(x+w-23,y+49),(x+w-16,y+58),(x+w-10,y+54),(x+w-19,y+45),(x+w-9,y+44)], fill="#ffd46a", outline=INK, width=2)

    box(45, 28, 1190, 578)
    box(45, 28, 1190, 54, "#1c3564")
    for x in (68, 87, 106):
        draw.ellipse((x, 51, x+9, 60), fill="#a5bdeb")
    text(138, 44, "iLearn Lesson Studio", 20, "white")
    text(972, 44, "Teacher screen mockup", 19, "white")
    text(75, 96, "iLearn", 34, ACCENT, True)
    text(208, 109, "Lesson Studio  /  Junior Cycle English", 19)
    for i, label in enumerate(("Outcome picker", "Lesson canvas", "Choice board", "Save lesson")):
        x = 75 + i * 286
        box(x, 151, 270, 42, ACCENT if i == index else "#edf2fc")
        text(x + 13, 161, label, 19, "white" if i == index else INK, True)
    box(75, 211, 1130, 368, "#f2f5fc")
    text(98, 229, title, 32, bold=True)

    def field(x, y, width, label, value, dropdown=False):
        text(x, y, label, 17, bold=True)
        box(x, y+26, width, 48)
        text(x+13, y+37, value, 19)
        if dropdown:
            draw.polygon([(x+width-30,y+47),(x+width-17,y+47),(x+width-24,y+55)], fill=ACCENT)

    if index == 0:
        field(99, 290, 330, "Subject", "Junior Cycle English", True)
        field(449, 290, 430, "Learning outcome", "Reading: character development", True)
        field(899, 290, 280, "Year", "Second Year", True)
        if active:
            box(449, 369, 430, 94, "#dce6fa")
            text(465, 384, "Selected reading outcome", 18, bold=True)
            text(465, 418, "Explore how a character changes in a story.", 17)
        else:
            box(449, 369, 430, 94)
            text(465, 384, "Reading: character development", 18, bold=True)
            text(465, 418, "Reading: language and style", 17)
        button(99, 505, 262, "Use selected outcome", active)
    elif index == 1:
        field(99, 288, 1080, "Lesson focus", "Explain how Mia changes in the story, using a line as evidence.")
        button(99, 386, 221, "Generate lesson", active)
        if active:
            for i, (head, detail) in enumerate((
                ("Hook", "Read the extract aloud"),
                ("Worked example", "Link a change to a quote"),
                ("Practice", "Find a second clue"),
            )):
                x = 99 + i * 365
                box(x, 452, 345, 95)
                text(x+15, 465, head, 20, bold=True)
                text(x+15, 504, detail, 18)
    elif index == 2:
        text(99, 286, "Shared success criteria", 19, bold=True)
        text(99, 318, "Explain how Mia changes and support your answer with a line from the text.", 21)
        for i, (name, detail) in enumerate((
            ("Write", "Write two sentences and add a quote."),
            ("Explain aloud", "Say what changes and read your quote."),
            ("Draw a storyboard", "Draw before and after. Label with a quote."),
        )):
            x = 99 + i * 365
            box(x, 372, 345, 156, "#dce6fa" if active and i == 1 else "white")
            text(x+17, 390, name, 23, bold=True)
            style = font(19)
            draw.multiline_text((x+17, 441), wrap(draw, detail, style, 303), font=style, fill=INK, spacing=8)
        if active:
            text(466, 536, "Oral route preview", 17, ACCENT, True)
    else:
        text(99, 288, "How Mia changes in the story", 26, bold=True)
        text(99, 332, "Junior Cycle English  ·  Second Year", 19)
        button(99, 391, 210, "Save as HTML", active)
        if active:
            box(99, 461, 708, 76, "#e0f0ea")
            text(115, 483, "Saved  ·  mia-character-change.html", 22, "#1a553b", True)

    box(45, 621, 1190, 83, "#1c3564")
    style = font(22)
    draw.multiline_text((66, 635), wrap(draw, narration, style, 1146), font=style, fill="white", spacing=7)
    return img

def render():
    ROOT.mkdir(exist_ok=True)
    segments = []
    for index, (_, narration) in enumerate(SCENES):
        frames = [ROOT / f"{index}-{step}.png" for step in (0, 1)]
        for step, frame in enumerate(frames):
            screen(index, bool(step)).save(frame)
        words = ROOT / f"{index}.txt"
        words.write_text(narration)
        wav = ROOT / f"{index}.wav"
        run("ffmpeg", "-y", "-f", "lavfi", "-i", f"flite=textfile={words}:voice=slt",
            "-af", "adelay=350,apad=pad_dur=1.6", str(wav))
        video = ROOT / f"{index}.mp4"
        run("ffmpeg", "-y", "-loop", "1", "-framerate", "24", "-i", str(frames[0]),
            "-loop", "1", "-framerate", "24", "-i", str(frames[1]), "-i", str(wav),
            "-filter_complex_threads", "1", "-filter_complex",
            "[0:v][1:v]overlay=enable='gte(t,3.8)',format=yuv420p[v]",
            "-map", "[v]", "-map", "2:a", "-shortest", "-c:v", "libx264",
            "-preset", "ultrafast", "-c:a", "aac", str(video))
        segments.append(f"file '{video.name}'")
    listing = ROOT / "segments.txt"
    listing.write_text("\n".join(segments))
    run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c", "copy", "-movflags", "+faststart", ROOT.name + ".mp4")

if __name__ == "__main__":
    render()
