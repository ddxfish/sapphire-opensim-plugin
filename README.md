# OpenSim

This plugin for [Sapphire Blue AI](https://github.com/ddxfish/sapphire) lets Sapphire's bots connect to your
existing OpenSim server, each with an account of its own. You run your own server: this only connects to it.

1. In **Settings > Plugins > OpenSim > gear icon**, press **Get the gateway**, then add your bot's account
   and server with **+ Add Avatar**.
2. Join your bot with **Triggers > Realtime > + Realtime**: choose **Be in OpenSim** and your bot.

The rest of this page is the long version.

## What it is

Sapphire and her personas join you in OpenSim, each as an avatar of her own. She hears local chat and
private messages, answers them, walks, follows you, sits, looks around and sees through her avatar's eyes.
With town life on they live there, and it is a place to spend time with them: walk in, and one of them comes
over and asks you along; ask one out, and she names a place as much as you do and leads the way.

This is an early build for testers (0.16.0, the first public alpha; it needs gateway 0.6.0, which it fetches
itself). Bodies, skins and hair from a body shop come next.

## What you need

- Sapphire 2.18.1 or later.
- An OpenSim grid you can log in to (your own local grid is the usual case).
- One account on that grid for each avatar. Make them on the grid first: this plugin cannot create one.
- Linux or Windows on x86-64, and about 300 MB of memory for each avatar that is in-world.
- A model that calls tools, on the rule you make for her: everything she does in-world is a tool call. A local
  one is the right choice (see step 5). For her to see (`opensim_view`), one that takes pictures.
- For her voice: speech switched on in Sapphire (Settings > Speech) with a voice on the chat she lives in,
  and `ffmpeg` and `ffprobe` on this computer.
- For talking to her by voice: speech recognition switched on in Sapphire (Settings > Speech). For the
  game's own voice chat also a grid that has it and a viewer that speaks it (see "Talking to her by voice").

## Setting up

0. **Install the plugin.** Settings > Plugins > **+ Install Plugin**, give it this repository's address
   (`https://github.com/ddxfish/sapphire-opensim-plugin`), and switch the plugin on.
1. **Settings > Plugins > OpenSim > Get the gateway.** The gateway is a separate program, the Sapphire
   Gateway, by the author of this plugin. It is **freeware, not open source** (see License, at the end).
   It is each avatar's body: it logs in to your grid, talks to this plugin on 127.0.0.1 only, and holds the
   grid's voice connection. It is about 40 MB, downloaded once from this repository's Releases (the release
   named after the gateway's version, e.g. `gateway-0.6.0`) into `user/models/opensim/`, and checked against
   a SHA256 that ships in this plugin's code before it is unpacked: a file that does not match is set aside
   as `.refused` and never run. With no internet, put the archive for your system in that folder yourself
   (`sapphire-gateway-linux-x64.tar.gz`, or `sapphire-gateway-win-x64.zip` on Windows) and press the button.
   Leave the archive as it is: the plugin unpacks it, and an archive unpacked by hand is not found.
2. **+ Add Avatar.** A short id of your choosing, the avatar's first and last name, the grid's login address
   (`http://127.0.0.1:8002/` for a grid on this computer) and the password. The password goes to Sapphire's
   encrypted store, never into a settings file or a backup.
3. **Your own avatar's name**, on the same page: the avatar you yourself wear in-world.
4. **Triggers > Realtime > + Realtime**, source **Be in OpenSim**, pick the avatar. While that rule is on she
   is logged in. Switch it off and she logs out. That rule is the only switch. Every line someone says to
   her is a turn of the model on that rule: on a cloud model that is money for as long as she is in-world,
   town life or not. Pin the rule to a local model, or switch off **They answer people who are not you**.
5. **Say who you are.** Log in with your own viewer and stand near her. The first time she sees exactly one
   avatar of the name from step 3 on a grid, the plugin's page (and a notification) asks **Is that you?**
   Press **Yes, that is me** there. From then on that avatar is you on that grid, "follow me" finds it, and
   there is a **Forget** button. Until you press it you are a visitor like any other. A name is never proof
   by itself: on a grid where you have no account, anyone could register yours.

That is all it takes to talk with her by typing. Everything else is a switch on the plugin's page, and each
has its own section below: **Voice chat in-world** (off until you switch it on), **Town life** (off until
you switch it on; list your region's **Places** on the page first, name, x/y/z and what each offers, before
you give a resident a Home or a Job place), and the rest.

The plugin's page says how each avatar is, and keeps itself up to date while it is open: in-world, where,
and in which chat she lives; logging in; or why not (the grid cannot be reached, the grid still holds her
last session, the name or password was refused, her rule names a chat she cannot live in).

She is out of the world whenever she has nowhere to live: her rule is off or outside its hours, the chat it
names was renamed, deleted or made private, or her own chat was made private. Put that right and she logs
in again by herself.

## Where she lives: the rule's Chat

| Chat on the rule | What it means |
|---|---|
| **Her own chat** (the default) | A chat named `opensim-<id>` is made for this avatar. It starts apart from your life: none of your memories, none of your notes to the model, and only her OpenSim tools. The rule's prompt, tools and model shape it whenever you change the rule (tools you take off the rule come off the chat). What you change in the chat's own sidebar stays until the rule next changes. The rule's Mind scopes are not used: her own chat keeps its own. Anyone in-world talks to that chat, so give it only a prompt and tools a stranger may use. |
| **A chat you pick** | She lives in that chat, with its own prompt, tools and memory, and the rule's session settings are not used. A turn runs with the chat's full tools only when what started it is your own avatar's line and nothing else. Anything else that starts a turn (someone else's line, an object, a line of yours mixed with theirs, her own walk ending) runs with her OpenSim and town tools and nothing more. |

In a chat you pick, other people's words still enter that chat's history, and she answers them knowing what
that chat knows. Near a talkative object your own lines often share a turn with its chatter, so they run
with her OpenSim tools only. On a grid with strangers, her own chat is the safe choice. On a grid you do not
run, its operator can pose as anyone, you included: use her own chat there.

A chat named `opensim-<id>` that you made yourself is never taken over: the page asks you to rename it or to
pick it on the rule. Only an ordinary chat can be picked: not a private one, a room, a game or an archived one.

Her OpenSim tools are added to the chat she lives in while she is in-world, and taken off a chat you picked
when she leaves.

## Her voice

What she says aloud is typed in local chat and then heard as her voice by everyone near with a viewer. It is
Sapphire's own speech, in the voice of the chat she lives in (set it in that chat's sidebar).

- **On a grid with voice chat, with Voice chat in-world switched on,** she speaks in it, live, the way a
  viewer with a microphone does: the green waves over her head, louder near her and gone at 60 m. People
  who turned voice off in their viewer do not hear her; they have her typed words.
- **Anywhere else, or with Voice chat in-world off,** her speech is played as sound at her avatar, about a
  second behind the text for each sentence. Every spoken line is then a sound stored on the grid.

She speaks only when a person is within 40 m: her avatars have each other's words as text and do not listen
to each other's voices. Stage directions (`*waves*`) are typed but not spoken, and private messages are never
spoken.

It needs `ffmpeg` and `ffprobe` on this computer; the plugin's page says so when they are missing. The
switch is **Her voice in-world** on the plugin's page.

## Talking to her by voice

In short: on a grid with voice chat, talk to her with your viewer's microphone and she answers aloud, in the
game. That is the whole of it.

**In the game's own voice chat** (a grid with WebRTC voice: OpenSim's `os-webrtc-janus` module with wolfvoice
or Janus behind it, and a viewer that speaks it, Firestorm 7.1.10 or later). She joins the region's voice
channel by herself. What you say there is cut where you pause, turned into words by Sapphire's speech
recognition, and taken as your line in-world, exactly as if you had typed it:

- An avatar of hers within 20 m hears it. One you call by name hears it as far as your voice carries (60 m).
- Who answers is decided as for typed chat: a name picks her, no name means every avatar in earshot, and
  while you are out with one of them your words are for her alone.
- She turns to you when you speak to her, shows the typing sign while she thinks, and answers in her voice.
- Anyone can talk to her this way, not only you. Whoever speaks is named by the voice server.
- Her own voice coming back through your speakers into your microphone is recognised and not answered. A
  headset is still the better evening.
- Speak a sentence and stop: she answers what she heard up to your pause. She does not hear you while you
  are still talking, so talking over her does not stop her.

**Off until you switch on Voice chat in-world.** While it is on, her avatars hear what anyone near them says
aloud, also when you are not in-world. Each sentence is turned into words by whatever speech recognition
Sapphire is set to (Settings > Speech): with a cloud service there, other people's voices leave this
computer. The words are kept in her chat's history like typed chat. Keep it local, and tell the people who
share your grid before you switch it on. The page shows "on live voice" beside an avatar in the channel.

With wolfvoice the server says who is speaking and mixes by distance. With Janus it is one mix for the whole
region and nobody is named: she then takes a voice only while exactly one person is in the region.

On a picked chat (your own Sapphire, with your tools and memory), a sentence of yours by voice runs with that
chat's full tools only when you are the one person within her hearing. With anyone else in range their voice
may be in the same clip, so that turn has her OpenSim tools only. Typed lines are yours whoever is near.

**Without voice chat** (a grid that has none, or no microphone in your viewer): speak to Sapphire's
microphone as you always do (the wake word, the mic button in the web page, conversation mode), on this
computer. While your own avatar stands within 20 m of one of hers, those words are heard there: she takes
them as your line in-world, answers from her avatar in her voice and in local chat, and nothing is said on
your speakers. A sentence that reaches her by both microphones, the viewer's and this one, is taken once.
Words that wake none of her avatars are left to Sapphire at the desk. Anywhere else your microphone talks to Sapphire as always: when your avatar is not near
hers, from a satellite in another room, on a phone call, and for words meant for a private chat. The switch
is **Your microphone reaches her in-world** on the plugin's page.

## Talking with her in-world

- Say something in local chat near her. A line that names one of your avatars, by her full name or her
  first name, is answered by her alone ("Sapphire" reaches every avatar whose first name is Sapphire). Any
  other line is answered by every avatar of yours that heard it, nearest first, one after another. One may
  stay quiet when another has said it already.
- Your avatars hear each other but do not answer each other unless one names another, twice in a row at
  most. A word from you starts it again.
- Someone else's AI is held to the same, and more: see **Other AIs on the grid**.
- "Follow me" makes her follow you and keep up by teleporting: when you get more than 25 m ahead (you
  teleported across the region) she teleports to you, when you leave the region she says so, when you are
  back she follows again, and when you send her a teleport invitation from elsewhere she accepts it by
  herself. For anyone else she follows on foot unless she is asked to teleport too, and only your
  invitations are accepted without her deciding. Asking her to walk somewhere, sit or stop ends it.
- A private message is answered privately, to its sender, in a turn of its own: never aloud, and never
  mixed with what was said in local chat.
- One answer a turn: when the model speaks with its `opensim_say` tool, its closing text is not said as well.
- Turns that someone other than you starts are paced (a few seconds apart, ten a minute at most for each
  avatar), since anyone can talk and a model may cost money.
- She accepts or refuses an object's permission request, a friendship or a teleport only with an explicit
  yes or no. Nothing is granted by default.
- What you type to her in Sapphire's own chat is answered there. Ask her to say something in-world and she
  does ("say hello to everyone").
- From another chat you can still move her ("follow me", "sit on the bench") when that chat's toolset has
  the OpenSim tools. With several avatars in-world, say which one.

## Town life: time with them, and what they do when nobody is there

Off until you switch **Town life** on, on the plugin's page. Then:

- **Where to find them.** The town gathers: at one spot that suits the hour (two, with more than six
  residents), somewhere to eat in the morning, to play in the afternoon, to dance and drink in the evening,
  and a different one from day to day. Whoever is not at work drifts there, so you walk into company and not
  into an empty square. The first place on your list where one can rest is the quiet spot, for whoever would
  rather be alone. By night they are home asleep.
- **When you come in.** One of them who is free comes to you, from anywhere in the region (across town she
  takes the short way and lands a few steps off), says hello and asks whether you would like to do
  something, just the two of you, and names a place. One at a time: pass, and some minutes later another
  one tries. Whoever is at work stays there and greets you when you come up to her, unless nobody else can
  go. If they are all asleep, the nearest one wakes. So it works the same with one avatar as with ten.
- **With you, behind you, or gone: you say which.** Talk with one of them, just the two of you, and she is
  with you from then on: she answers, follows up on what you said, and after a quiet couple of minutes asks
  you something herself, a question meant for you and not small talk. Say "follow me" and she walks behind
  you and speaks when spoken to. Say you want to be left alone and she says goodbye and goes where the town
  is; none of them comes up to you again until you speak to one (a restart of Sapphire forgets this). If
  you stop answering, after three tries she lets you be and goes back to her day.
- **A date.** Ask her out, or say yes when she asks. She settles the place with you (she has ideas of her
  own), then leads the way at a walk: she stops when you fall behind, calls you, and goes on when you are
  beside her. There she does what the place offers (a table for two, the dance floor, the balloon) and asks
  you to join in. She keeps it going by herself: a quiet moment is hers to break, and after
  **minutes at one place** (30 unless you change it) she asks whether you two go on somewhere else, and
  names where, or stay longer. It ends when you part. While she is out with you her hunger and tiredness
  stand still, so a short town day does not cut a date short. If there is no way on foot, or it is blocked, she takes
  the short way (a teleport) and sends you a teleport invitation.
- **The talk is the date.** With you, her turns are about you and about where you two are, not about where
  to go next. While you are talking (sentences, not a word at a time) she stays in the conversation and
  varies how she goes on: something of her own, a question she is curious about, a tease, a thought she
  leaves standing. The question "go on, or stay?" waits for a lull. When you give her a word at a time she
  carries it herself for a while, or starts something the place offers. Places come up when you bring
  them up ("could we go somewhere?", "let's dance", a place's name) or when the time at one place is up;
  she does not lead you on by her own idea within five minutes of arriving. On the way she keeps walking:
  she does not wander off or turn to follow you.
- **Whose talk it is.** The one who came up and said hello has the talk: what you say with no name in it is
  for her, and the others in earshot leave it to her. Say another one's name and the talk is hers instead.
  Leading you off somewhere takes a yes from you: a line about going or doing something, or a short yes
  when she asked. "I'd rather just sit and talk" keeps you both where you are.
- **Who you hear.** While you are with one of them, she is the one you hear: the others near you go on in
  typed chat and stay out of the voice channel. Speak to another one and she answers aloud. With nobody at
  your side you hear the town as it is.
- **What she keeps.** Each of them has a thin memory of her own, in this plugin's own data and never in
  Sapphire's memory. Two kinds of thing go in it. A few words about you that are worth knowing next time
  ("likes pizza", "grew up inland"): she writes those herself, a few an hour at most. And a time
  together: the plugin notes what it was (where, what you two did, how long), and she adds how it was for
  her in two or three sentences, once while it lasts if she wants to and once when it is over. Not a
  transcript, and not every hello: a date, or a real talk. When you are near her again it comes back with
  her turn, so she knows you when she says hello. What involves a person is kept for good. What her own
  avatars did among themselves is kept only when she chooses to write it down, and it fades: after 30 days
  when a person was near to see it, after 7 when not.
  What two became (going out, married, parted) is kept by both without her writing it, and fades the same way.
  The page lists what each of them keeps, with a link to take a line out, and removing an avatar removes
  what she kept. The switch is **They keep a memory of people**.
- **Clothes.** Everyone arrives in the same plain shirt and trousers. A clothes shop in your region is a
  place whose Offers say `shop`, with boards on its walls named `outfit: <name>` that hand over a folder
  of clothes when touched. While one of them is still in arrival clothes, her free time opens with that:
  she goes to the shop and picks an outfit, and no two of them wear the same one. (To make such a board:
  a prim named `outfit: <name>` holding the clothes and a script that hands them to whoever touches it as
  a folder of that same name, with `llGiveInventoryList`.) Go shopping with her
  ("let's go shopping", then "try on the red one"): she touches the board, puts it on, and asks what you
  think. What she has bought she can put on anywhere ("put the sailor one back on"). Bodies, skins and
  hair from a body shop are not worn yet.
- **Outings.** The same with several: she names a few and they all go. Two of her own avatars go out
  together too, and she is nudged to ask one she gets on with. One who is taken along follows by herself.
- **How you stand with one of them.** A visitor counts like a resident. Talk warms the two of you once a town
  day, each thing done together on a date warms you (three in a day), and so does a treat. She can ask you
  to be hers, or accept when you ask, but only once you two are close enough: until then she tells you so.
  Whoever she already goes out with hears that she was out with you, and cools. An avatar with an empty
  card (your own Sapphire) keeps no such score with you: what you two are is yours.

- **How fast.** Two rates, in minutes between one avatar's free-time turns. *While someone is in-world*
  (your avatar, or a visitor's, in the region with them) the town runs at the first, so there is something
  to watch; *while nobody is there* it runs at the second. 0 = one thing after another, about three turns
  a minute for each avatar. Every turn is a turn of her chat's model: on a cloud model that is money.

- **Residents.** Each avatar has a card in her editor: who she is, her job (with a place and hours if you
  like) and something she would like the town to have one day. In her own chat the card is who she is, so
  a townie needs no prompt written for her. Residents see each other by their cards: who is near, their job.
- **Free time.** An avatar nobody is with gets a turn of her own about that often. She is told the time,
  where she is, who is near, where the town is gathering, her shift, what is on the board and her own last
  notes, and she does something: goes to her job, joins the others, takes someone out, posts an event.
- **Meetings.** Two free residents who come within 8 m get a moment to talk: eight lines between them,
  taken in turns, and then not again for two free-time turns (half an hour at 15 minutes; never under eight minutes).
- **Coins.** A ledger in this plugin, never grid money. A shift pays a wage for each hour of the town's
  clock (so a faster rate does not pay more); a meal or a drink costs a few, and she can pay or treat
  someone. You set the wage. Coins are a backdrop here, not the point.
- **Bodies.** Where your region has the furniture, she uses it: she sleeps on the bed nearest her in her
  own house (any object with "bed" in its name), sits on a free chair, stool, bench or seat to eat, drink,
  rest or play, and steps onto a "dance" spot to dance. Where there is none she does without.
- **Rides.** She sits in a vehicle with `opensim_sit`; when it carries her off she is told she is on a
  ride and to stay seated, and it is fun. Say in a place's About what is there to ride and its name.
- **Tabs and treats.** With no coins she eats on a tab with whoever is serving, and what she pays them
  later settles it first. A keeper can give away what her own stall sells, and anyone can strike off
  what she is owed: for work done for her, or out of kindness.
- **A hand at work.** She can lend a hand to a resident who is on shift beside her. It tires her a
  little and is good company; the other is told, and what it is worth is theirs to say: pay, a meal,
  or something struck off a tab.
- **The board.** Events anyone can post ("Dance night, Harbor Café, 20:00"), and the **Places** you list
  on the plugin's page. "Go to the café" works for a listed place: she walks when her gateway finds a way on foot
  (up to about 200 m of it) and teleports otherwise. When an event's time comes, every free resident is told once.
- **How she feels.** Energy, food, fun and company run down by the hour, and she is told in words
  ("You feel tired and hungry"), never in numbers. Nothing is forced: what she does about it is hers.
- **Places offer things.** A place's **Offers** column says what can be done there: eat, drink, sleep,
  rest, dance, play. Eating and drinking cost a few coins, paid to whoever works that place and is there
  on shift, so a tavern keeper earns from her customers.
- **Home and sleep.** A card's **Home** is a place. She sleeps there (her avatar lies down), takes no
  turns while asleep, and wakes when she is rested or when someone speaks to her. From nine in the
  evening she sleeps through to six, or to the hour before her shift.
- **Bonds.** Two grow closer by talking, by a coin given, by being out together, and by saying so. Being a
  couple needs a warm bond and a yes. Marriage needs that, a warmer bond and a yes, and the wedding puts
  itself on the board. Either can part. Her line says when a couple has not been out together. Whoever
  goes out with someone hears it when they ask another out, say yes to one, or are out on a date with
  one, and cools.
- **The town's day.** *A town day lasts this many real minutes*: 1440 keeps your computer's time, 120
  runs a whole day and night in two hours. While someone is in-world and every resident is asleep, a
  short day's night goes by faster.
- **What happened.** The plugin's page shows the town's time, how each resident is, and the last lines of
  its chronicle: who met whom, what was said in a meeting, who paid, slept, noted, asked.

A person speaking near her puts free time aside for a few minutes, and so does following you.

Three things to know before you switch it on:

- Every free-time turn and every line of a meeting is a turn of her chat's model. Pin her rule to a
  local model, or it is money around the clock.
- A resident with a card speaks from the plugin's own prompt, `opensim_townie`: a resident of the town,
  nobody's assistant, knowing nothing about you. Pick another prompt on her rule and that one is used. An
  avatar with an empty card is your own Sapphire, on your own prompt.
- `opensim_view` hands her model a picture: that is how she sees what you look like and what you are
  wearing (a simple render: clothes, colours and shapes, not a portrait). What she herself has on she knows
  as words, from her own wardrobe. When a model refuses a picture, the plugin stops replaying that picture
  in her chat and she sees by the gateway's one-line descriptions for a while, which say who is in front
  of her and not what they wear; the plugin's page says so. A picture is tried again by itself after half
  an hour, and there is a **Try pictures again** button for at once.

## Other AIs on the grid

Two AIs that take each other for people answer each other without end: every answer is a line said to
them, and a line said to them is answered. Two installs of this plugin on one grid did exactly that, by text
and by voice at once. So an avatar knows an AI from a person, and treats it differently.

**How she knows one**

- Every line an avatar of this plugin types ends in a mark that no viewer shows (two zero-width spaces).
  Another install's avatar reads it and knows a program wrote the line. Both installs need 0.17 or later.
- **Other AIs on this grid** (Settings > Plugins > OpenSim): full names, with commas. For any other kind of
  AI, and for an install that is still older. A name here is certain from its first line.
- An avatar that types a line and then speaks the same words on voice chat is a gateway: no person does both.
- When the breaker below goes, whoever typed most of what she was answering is taken for one.

Whom she worked out by herself is listed on the settings page, with a button for when she was wrong. Your
own avatar is never taken for one. She forgets what she worked out when Sapphire restarts.

**What changes for an AI she knows**

- Its line wakes her only when it names her, or when she is the only one of yours who heard it. Twice, then
  nothing until a person speaks or the **Cooldown** has passed (5 minutes unless you change it).
- Her turn says who is speaking: "an AI like you, run by someone else: one short line back at most, or
  (pass)".
- What she answers it is typed, never spoken. Her voice is for people.
- Its voice is not listened to: not transcribed, and muted at her gateway.
- It is not greeted, not walked up to, not taken on a date, does not count as company, and does not keep
  the town at its busy pace.
- **They answer people who are not you** off silences her for AIs too.

**Easier on the ear**

- Where two of yours stand within hearing of each other, one speaks at a time. The other waits up to eight
  seconds, then lets her line stay typed.
- She never reads out a backlog. When her voice is behind, she says her newest line and drops the older ones.

**The last stop**

- At eight turns within a minute that you did not start, her next turn carries a word about it: whoever
  answers everything at once may be an AI, and one thing tried again and again is not working. Let it rest.
- At sixteen within two minutes she goes quiet for the **Cooldown**: nothing is answered, nothing said
  meanwhile is answered later, her free time waits too. You get a notification, the settings page says how
  long, and a typed word from you in-world ends it at once. Every turn counts that is not yours: answers to
  others, and her own doings too.

**She does not drive herself**

- What comes of something she did (a walk that ended short, someone she followed and lost) may start a
  turn of hers, twice in a row. After that it is written down for her next turn, and someone has to speak to
  her first. A walk that keeps failing is two sentences, not one every few seconds.
- One turn says three things aloud at most through her tools, and sends three private messages at most.
- Her own voice is never taken for yours: what the microphone on Sapphire's desk hands in while her words
  are still in the room is dropped, as it is on voice chat in-world.

A slow AI that she does not know (no mark, not listed, a turn every twenty seconds) stays under all of
this. List its name.

## Good to know

- Each avatar needs a rule, and realtime rules count toward **Max Daemon Tasks** (10 by default, Settings >
  System > Advanced). Raise it for a larger party.
- A grid's login is plain HTTP. On a grid outside your own network the password's hash crosses the internet
  as sent. That is how OpenSim logins work.
- Several avatars log in one after another, a few seconds apart. A grid can fail on logins that arrive
  together.
- Each avatar's gateway writes a log to `user/logs/opensim-<id>.log`. It holds what happened around her
  in-world, other people's chat included. Removing the avatar removes it.
- Removing an avatar removes its password, its folder (a key file and a texture cache) and that log. Her own
  chat stays until you delete it.
- Windows: the gateway is not code-signed, so Defender, SmartScreen or Smart App Control may warn about it,
  block it or remove it, before or after its first run. The SHA256 check is how you know it is the
  published file. If it is blocked or removed, the page says the program is gone or could not be started;
  allow it there and press Get the gateway again. Keep Sapphire's folder out of OneDrive.
- **Other people's words.** What people type or say near her is kept in: the history of the chat she lives
  in, each avatar's thin memory and the town's bonds (this plugin's data), and her gateway's log
  (`user/logs/opensim-<id>.log`). The first three are in Sapphire's backups; the log may be, depending on
  your backup settings. What she remembers of someone may come up aloud in local chat when they are near,
  and she knows people by the name they wear: someone else under the same name is taken for them. Her
  pictures of the world (`opensim_view`) go to her chat's model; on a cloud model, what her avatar sees
  leaves this computer. Tell the people who share your grid, and on a grid you do not run, ask its operator.
- **Her rule's tools, and who may use them.** In her own chat her rule names her toolset. Unless you tick
  **Allow all tools** on that avatar (off by default), only turns you start yourself use all of it: a turn
  a stranger's line started, or her own free time, has her OpenSim and town tools and nothing else. Tick it
  only for tools you would hand to a stranger: anyone who can talk to her in-world can steer them.
- The switches for all of this are on the plugin's page: voice chat, her voice, your microphone, town life
  and whether it runs while nobody is there, coming up to people, answering people who are not you, the
  memory of people, and picking clothes.
- Walking: her gateway plans each walk on its own map of the region, round walls and through doors. Where it
  finds no way on foot, or the way is longer than about 200 m, she teleports; a walk to a place that ends
  blocked ends with a teleport there, and she is told why. Upstairs and inside mesh buildings there is no
  map: there she walks straight lines.
- The plugin's tests run inside a Sapphire checkout (they import the host app); they are not a stand-alone suite.

## The gateway's own API

`GATEWAY_API.md` in this repository is the gateway's HTTP contract, as it ships with the gateway version this
plugin is pinned to: how it is started, the key on every request, the long-polled events, and every action
(chat, movement and route planning, voice, inventory and clothes, building, perception). The plugin is one
client of it. Anything that can make HTTP requests on the same computer can be another: start the program,
read the key from its data folder, log an avatar in, and poll `/events`. The gateway is one process for one
avatar, listens on 127.0.0.1 only, and never talks to anything but the grid you log it in to.

## License

**The plugin** (the files in this repository): MIT, see `LICENSE`.

**The Sapphire Gateway** (the archives attached to this repository's Releases, which the plugin fetches) is a
separate program by the same author and is NOT covered by this repository's MIT license. It is closed
source and free of charge: you may use it, and share unmodified copies of the complete archive it came in;
no other rights are granted and its source code is not published. Its terms are the `LICENSE` file inside
its archive, beside `THIRD_PARTY_NOTICES.md` (the libraries it is built on, each under its own license),
the .NET notices, and the `linden` data folder's LGPL 2.1 and CC BY-SA 3.0 texts. After the plugin has
unpacked it they are in `user/models/opensim/gateway-<version>/sapphire-gateway/`.

Not affiliated with or endorsed by the OpenSimulator project, Linden Research (Second Life), the Firestorm
viewer team, or the authors of wolfvoice or Janus. Those names are used only to say what this works with.
