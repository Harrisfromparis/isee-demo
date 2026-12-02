"""Render Bealach teacher and student screen mockups as narrated MP4s."""
from pathlib import Path
from PIL import Image, ImageDraw
from render import font, wrap, run

STEPS = ["Start", "Take it in", "Make sense", "Have a go", "Show it", "Check and close"]
TEACHER = [
 ("Set the learning goal", "Explain how a character changes in a story.", "Use a line from the text to explain the change.", "Save goal", "Start with one clear goal. Here, students explain how a character changes and use a line from the story as evidence."),
 ("Choose how to present the text", "Read the extract aloud while students follow the text.", "Highlight the moment Mia decides to speak.", "Add reading support", "Give students two ways into the same text. Read it aloud and highlight the moment the character decides to speak."),
 ("Model a worked example", "Before: Mia stays quiet. After: Mia speaks up.", "Evidence: “I’ll go first,” Mia said.", "Add worked example", "Show the link between the change and a line from the story. Mia was quiet at first. Saying she’ll go first is evidence that she speaks up."),
 ("Give a clear first task", "Underline a line that shows the change.", "Starter: At first Mia … Later she …", "Add first task", "Ask students to underline one line. Offer a sentence starter so they can begin right away."),
 ("Offer ways to answer", "Write two sentences  •  Say it aloud  •  Draw and label", "Every answer explains the change and uses evidence.", "Use these choices", "Give students a choice in how they answer. Keep the same success criteria for each option."),
 ("Plan the final check", "Can I explain the change and point to my evidence?", "Review what students say they still need.", "Run on the digital cards", "Use a final check to see what landed. Open the digital cards so students can mark their own progress.")
]
STUDENT = [
 ("Do I know the goal?", "I can explain how Mia changes in the story.", "I’ll use a line from the story as evidence.", "YES", "Read the goal. When you know what you’re learning and what a good answer needs, tap YES."),
 ("Can I take in the information?", "Mia stayed quiet while the others talked.", "“I’ll go first,” Mia said.", "I NEED…", "Read or listen to the extract. If you need the words read aloud again, tap I NEED and ask for that support."),
 ("Does it make sense yet?", "At first, Mia stays quiet.", "Later, she volunteers to go first.", "NOT YET", "If the example still doesn’t make sense, tap NOT YET. Your teacher can explain it a different way and you can check again."),
 ("Do I know what to do first?", "Find a line that shows Mia speaking up.", "“I’ll go first,” Mia said.", "YES", "Once you understand the example, go on to Have a go. Find and underline the line that shows Mia speaking up."),
 ("Can I show what I learned?", "My choice: Say it aloud", "Mia changes from staying quiet to speaking up.", "YES", "Pick a way to show what you learned. Here, say how Mia changes and quote the line that helped you work it out."),
 ("What can I do now?", "I can explain the change and give evidence.", "Next time I’d like the extract read aloud again.", "YES", "Check what you can do now. You can also say what helped or ask for support next time.")
]

def render(role, scenes):
 slug = f"bealach-{role}-demo"
 folder = Path(slug)
 folder.mkdir(exist_ok=True)
 segments = []
 for i, (heading, first, second, action, voice) in enumerate(scenes):
  for active in (False, True):
   im = Image.new("RGB", (1280,720), "#e8ede7")
   d = ImageDraw.Draw(im)
   def label(x,y,t,size=24,color="#15332c",bold=False):
    d.text((x,y), t, font=font(size,bold), fill=color)
   def box(bounds, color, radius=14):
    d.rounded_rectangle(bounds, radius=radius, fill=color)
   box((49,32,1231,608),"#ffffff",19)
   box((49,32,1231,100),"#15392f",19)
   d.rectangle((49,70,1231,100),fill="#15392f")
   for k in range(3):
    d.ellipse((70+k*19,61,80+k*19,71),fill="#afcfbc")
   label(130,53,"posting.autismandme.ie/bealach",20,"#ffffff")
   label(930,53,f"{role.title()} screen mockup",19,"#ffffff")
   label(78,117,"Bealach",33,bold=True)
   label(250,128,"UDL for Irish classrooms",20)
   label(883,129,"Plan a lesson   /   Six Steps",19)
   for k,step in enumerate(STEPS):
    x=77+k*188
    box((x,178,x+177,229),"#235844" if k==i else "#edf4ef",11)
    label(x+9,194,f"{k+1}  {step}",17,"white" if k==i else "#25473b",True)
   box((81,250,1199,575),"#f3f7f3")
   label(105,270,"JUNIOR CYCLE ENGLISH  ·  CHARACTER CHANGE",17,"#31574a",True)
   label(104,311,heading,34,bold=True)
   for j, line in enumerate((first,second)):
    box((104,369+j*57,1156,417+j*57),"white",8)
    label(122,380+j*57,line,23,bold=j==0)
   if role=="student":
    options=["YES","NOT YET","I NEED…"]
   else:
    options=[action]
   for j, opt in enumerate(options):
    x=105+j*174
    w=160 if role=="student" else 350
    chosen=active and opt==action
    box((x,494,x+w,550),"#20583e" if chosen else "#dce9df",10)
    label(x+16,509,opt,22,"white" if chosen else "#204a37",True)
    if chosen:
     d.polygon([(x+w-31,530),(x+w-31,557),(x+w-25,551),(x+w-17,560),(x+w-12,556),(x+w-21,547),(x+w-11,546)],fill="#ffcc58",outline="#182b23",width=2)
   box((49,622,1231,705),"#15392f")
   d.multiline_text((71,636),wrap(d,voice,font(22),1125),font=font(22),fill="white",spacing=8)
   im.save(folder / f"{i}-{int(active)}.png")
  txt = folder / f"{i}.txt"
  txt.write_text(voice.replace("’", "'").replace("“",'"').replace("”",'"'))
  wav = folder / f"{i}.wav"
  run("ffmpeg","-y","-f","lavfi","-i",f"flite=textfile={txt}:voice=slt","-af","adelay=350,apad=pad_dur=1.6",str(wav))
  seg = folder / f"{i}.mp4"
  run("ffmpeg","-y","-loop","1","-framerate","24","-i",str(folder / f"{i}-0.png"),"-loop","1","-framerate","24","-i",str(folder / f"{i}-1.png"),"-i",str(wav),"-filter_complex_threads","1","-filter_complex","[0:v][1:v]overlay=enable='gte(t,2.4)',format=yuv420p[v]","-map","[v]","-map","2:a","-shortest","-c:v","libx264","-preset","ultrafast","-c:a","aac",str(seg))
  segments.append(f"file '{seg.name}'")
 listing=folder/"segments.txt"
 listing.write_text("\n".join(segments))
 run("ffmpeg","-y","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",slug+".mp4")

if __name__=="__main__":
 render("teacher", TEACHER)
 render("student", STUDENT)
