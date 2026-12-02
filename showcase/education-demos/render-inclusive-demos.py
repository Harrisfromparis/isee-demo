"""Add accessible, illustrated context and six-second bookends to the demo films."""
from pathlib import Path
from PIL import Image, ImageDraw
from render import font, wrap, run

COLORS = ("#ffd36f", "#a9e8d4", "#d9c8ff", "#ffb8cb")
INK = "#192445"
DEMO = {
    "bealach-teacher": ("Bealach", "Teacher demo", "bealach-teacher-demo.mp4",
        ["Plan one goal for learners with a wide range of abilities.",
         "Build in clear instructions, examples and ways to answer.",
         "Give students predictable steps and plan support before class."]),
    "bealach-student": ("Bealach", "Student demo", "bealach-student-demo.mp4",
        ["Follow the Six Steps at your own pace.",
         "Tell your teacher what makes sense and what help you need.",
         "Show what you learned in a way that works for you."]),
    "ilearn-teacher": ("iLearn", "Teacher demo", "ilearn-teacher-demo.mp4",
        ["Choose a curriculum outcome for the whole class.",
         "Generate one lesson and review different ways to reach the goal.",
         "Save the lesson and bring it to your next planning meeting."]),
}

def make_card(path, title, labels, lines, caption, index, hero=False):
    im = Image.new("RGB", (1280,720), "#f8f6ff")
    d = ImageDraw.Draw(im)
    d.rectangle((0,0,1280,18), fill=COLORS[index % len(COLORS)])
    for k,color in enumerate(COLORS):
        d.rounded_rectangle((64+k*33,44,91+k*33,70), radius=8, fill=color)
    d.text((211, 44), "AUTISM & ME", font=font(22, True), fill=INK)
    d.text((64, 106), title, font=font(76 if hero else 49, True), fill=INK)
    for k,(label,line) in enumerate(zip(labels,lines)):
        x = 64 + k*392
        color = COLORS[(index+k)%len(COLORS)]
        d.rounded_rectangle((x,226,x+368,554), radius=23, fill=color)
        if k == 0:
            d.ellipse((x+38,252,x+66,280), fill=INK)
            d.rounded_rectangle((x+27,284,x+77,309),radius=10,fill=INK)
        elif k == 1:
            for offset in (0, 15, 30):
                d.rounded_rectangle((x+30,255+offset,x+81,262+offset),radius=3,fill=INK)
        else:
            d.line([(x+32,279),(x+50,294),(x+80,258)],fill=INK,width=8)
        label_font = font(29, True)
        if d.textlength(label, font=label_font) > 310:
            label_font = font(24, True)
        d.text((x+29,326), label,font=label_font,fill=INK)
        style = font(26)
        d.multiline_text((x+29,383),wrap(d,line,style,308),font=style,fill=INK,spacing=10)
    d.rounded_rectangle((64,589,1216,691),radius=17,fill=INK)
    style = font(23)
    d.multiline_text((87,600),wrap(d,caption,style,1100),font=style,fill="white",spacing=8)
    im.save(path)

def clip(directory, number, title, labels, lines, caption, seconds):
    img = directory / f"{number}.png"
    make_card(img,title,labels,lines,caption,number,seconds==6)
    words = directory / f"{number}.txt"
    words.write_text(caption.replace("’", "'"))
    out = directory / f"{number}.mp4"
    run("ffmpeg","-y","-loop","1","-framerate","24","-i",str(img),"-f","lavfi",
        "-i",f"flite=textfile={words}:voice=slt","-t",str(seconds),"-af","adelay=300,apad",
        "-ar","48000","-ac","1","-c:a","aac","-c:v","libx264","-preset","veryfast",
        "-pix_fmt","yuv420p",str(out))
    return out

def render(slug, product, role, original, lines):
    folder = Path(f"{slug}-inclusive-work")
    folder.mkdir(exist_ok=True)
    intro = clip(folder,0,product,["WHO","WHAT","WHY"],[role,"Inclusive lesson planning","One goal, more ways to learn"],
                 f"{product}. A {role.lower()} for inclusive Irish classrooms.",6)
    about_text = {
        "bealach-teacher":"Plan clear steps and supports up front. A predictable lesson can ease student stress and reduce last-minute changes for teachers.",
        "bealach-student":"Clear steps help you know what comes next. You can ask for help and choose how to show what you know.",
        "ilearn-teacher":"Plan support and choices before class. This can ease student stress and give teachers fewer adjustments to make in the moment.",
    }
    about = clip(folder,1,"Plan for learner variability",["Who it helps","What you do","Why it helps"],lines,about_text[slug],14)
    cast = clip(folder,2,"Universal Design for Learning",["Engagement","Representation","Action & expression"],
                ["Build interest and offer meaningful choices.","Use text, audio and worked examples.","Let learners write, speak or draw."],
                "CAST's UDL Guidelines bring together engagement, representation, and action and expression. These choices help learners take an active part in their learning.",15)
    schools = clip(folder,3,"From one lesson to whole-school planning",["NCCA","NCSE","School self-evaluation"],
                   ["Start from the curriculum learning outcome.","Plan for access, participation and support.","Share approaches and review learner feedback."],
                   "Use the NCCA learning outcome as your starting point. Share inclusive approaches across departments and review student feedback together, in line with NCSE guidance and school self-evaluation.",18)
    outro = clip(folder,4,product,["PLAN","OFFER CHOICE","EXPLORE"],
                 ["Set one clear goal.","Give learners ways to take part.","autismandme.ie"],
                 "Plan one goal. Offer meaningful choices. Visit Autism and Me.",6)
    output = f"{slug}-inclusive-demo.mp4"
    inputs = [intro,about,cast,Path(original),schools,outro]
    cmd = ["ffmpeg","-y"]
    for entry in inputs:
        cmd.extend(["-i",str(entry)])
    filters = []
    for i in range(len(inputs)):
        filters.append(f"[{i}:v]fps=24,setsar=1,format=yuv420p,setpts=PTS-STARTPTS[v{i}]")
        filters.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=mono,asetpts=PTS-STARTPTS[a{i}]")
    labels = "".join(f"[v{i}][a{i}]" for i in range(len(inputs)))
    filters.append(f"{labels}concat=n={len(inputs)}:v=1:a=1[v][a]")
    run(*cmd,"-filter_complex_threads","1","-filter_complex",";".join(filters),"-map","[v]","-map","[a]",
        "-c:v","libx264","-preset","veryfast","-c:a","aac","-movflags","+faststart",output)

if __name__ == "__main__":
    for key,args in DEMO.items():
        render(key,*args)
