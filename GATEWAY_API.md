# Sapphire Gateway: API contract (v0.6.0)

The gateway is an AI's body in OpenSim: one program that keeps one avatar logged in to an OpenSim grid and serves
a local HTTP API. It was built for Sapphire, so the docs say "she", but any brain works: an LLM agent, a plugin,
a script. The brain talks only to this API and never to OpenSim directly.

## The process

- **One process is one avatar.** Start it as
  `sapphire-gateway [--listen http://127.0.0.1:9100/] [--data folder] [--parent pid]`. For more avatars, start
  more processes, each with its own port and data folder.
- `--listen`: the address it answers on. For `127.0.0.1` or `localhost` it answers on the other name too where
  the system allows. Keep it on loopback.
- `--data`: this avatar's folder (default: the folder it was started in). The gateway writes `gateway.env`
  (the key and the owner settings) and its texture cache there.
- `--parent`: it logs out and exits when that process is gone.
- It needs the `linden` folder that ships beside it. `/speak_audio` and `/voice_say` also need `ffmpeg` and `ffprobe` on the
  PATH; nothing else does.
- A wrong argument or a taken port is a one-line message and exit code 1. A clean stop (`/shutdown`, a signal,
  the parent going away) is exit code 0.
- Its output (a start line, the library's log, every event as a JSON line) never blocks, so it's safe to send
  to a file, a pipe or nowhere. Nothing in it is needed: everything comes through the API.
- It starts **logged out** and stays that way until `POST /login`. It reads no config file and never writes the
  password anywhere.

## Requests

All requests and responses are JSON.
- **Every request carries the key:** the header `Authorization: Bearer <KEY>`, with `KEY` from `gateway.env`
  in the data folder. Without it the answer is 401, which also tells you the gateway is up.
- **Every action is a POST** (send `{}` if there's no body). Only the reads `events`, `state`, `status`,
  `friends`, `anims`, `land` and `map` also answer GET.
- Requests run concurrently. Use the host the gateway was started with (`127.0.0.1` or `localhost`).
- Requests carrying a browser `Origin` header are refused with 403.
- Errors come back as `{"error": "..."}` with status:
  - 400: bad input, or something not found ("nobody called X nearby"). A missing required field can surface
    as a raw runtime message such as "Object reference not set to an instance of an object".
  - 401: the key is missing or wrong
  - 403: not allowed, or the grid refused a login (then with a `reason`, see `/login`)
  - 404: an unknown action
  - 409: the wrong moment, with a `reason`:

    | reason | meaning |
    |---|---|
    | `logged_out` | an action while she's logged out: `/login` first |
    | `reconnecting` | she was dropped and is logging back in by herself: try again shortly |
    | `logged_in` | a `/login` while she's already in |
    | `busy` | a `/login` while another login or a logout is still running |

- Positions are `[x, y, z]` in metres inside the region (0-256 on x and y; x is east, y is north, z is up).
  In replies they are rounded to 0.1 m (`/export` keeps 0.001 m).

**Naming things.**
- Objects go by `"id"` (UUID) or `"name"`: the closest one within range with exactly that name, else the
  closest whose name contains the text. For what she may only do to her own objects (`/edit`, `/delete`,
  `/take`, `/script`, `/link`, `/unlink`), a name only ever means one of hers, and an id that isn't hers is a
  403.
- People go by `"id"` or `"name"`. A name means the full name, else a first or last name, else part of one.
  If it fits more than one person the answer is a 400 listing who it could be, never a guess.
  - For what reaches someone who may not be here (`/im`, `/friend_offer`, `/friend_remove`, `/friend_accept`,
    `/friend_decline`, `/profile`, `/teleport_offer`), the name is looked up among the avatars in the region
    and her friends together, so a friend's exact name wins over a stranger's that merely contains it.
    `"to_id"`, `"from_id"` and `"to"` are accepted there too.
  - `/give` takes only `"to_id"` or `"to"`.
  - `/follow`, `/inspect` and `/view` look only among the avatars in the region.
- An empty string counts as not given (except `/edit`'s `description`, where it clears the description).

## Session: for whoever runs her (not her tools)

- `POST /login {grid, first, last, password}` → `{ok: true, name, id, region, position}`. One login attempt.
  `grid` is the grid's login URI, e.g. `http://127.0.0.1:8002/` (a missing `http://` is added). She arrives
  where she last logged out.
  - It answers once she has arrived in the region, usually within a second or two. The `online` event is
    emitted just before the reply.
  - The sim then streams her the objects around her over the next few seconds. Until it has, `/look` and
    `/scene` list few or no objects and `/view` shows bare ground. Give it about 5 s before trusting an empty
    answer.
  - If the grid says no, the reply is a 403 with its message and a `reason`:

    | reason | meaning | what to do |
    |---|---|---|
    | `key` | wrong name or password | stop and ask the owner |
    | `presence` | the grid still holds an old session for her (after a crash or a kill) | try again in about 10 s |
    | `no connection` | the grid can't be reached | try again later |

    Other reasons are passed through from the grid as they come.
  - 409 if she's already logged in (`logged_in`), reconnecting (`reconnecting`), or another login or logout
    is running (`busy`).
  - A `/logout` that arrives while the login is still in progress cancels it: the login answers 409
    `logged_out` and she is not left in-world.
  - Log several avatars in one after another. OpenSim's login service can fail when logins arrive together.
- `POST /logout` → `{ok: true}`. Logs her out and keeps running. Usually a second or two; allow 15 s. Safe to call when she's
  already out. A `disconnected` event follows.
- `POST /shutdown` → `{ok: true}`, then the process exits. Use this instead of killing it, so the grid doesn't
  keep a stale session. SIGINT, SIGTERM, SIGHUP and SIGQUIT also log out cleanly.
- `GET /status` works logged out: `{online: false, version, reconnecting, grid, settings}` (`grid` is null
  unless she's reconnecting). See Social for the online shape.
- While she's logged out, only `login`, `logout`, `shutdown`, `status`, `events`, `anims` and `admin/config`
  answer. Everything else is a 409.
- **Drops:** if the sim drops her (timeout, restart, kick), she logs back in by herself with backoff (5 s
  doubling to 2 min), at her last position, and emits `disconnected`, `reconnecting` and then `online`.
  `/status` shows `reconnecting: true` meanwhile, and `/logout` ends the attempts.

## Owner settings (not her tools)

`gateway.env` in the data folder is readable by its owner only (chmod 600; on Windows it's an ordinary file,
so keep the data folder somewhere private to the user):

| key | default | meaning |
|---|---|---|
| `KEY` | random | goes on every request. To choose your own, write `KEY=<16 or more characters>` there before the first start |
| `ALLOW_GIVE` | `false` | whether she may give inventory away (`/give`) |
| `ALLOW_SPEND` | `false` | whether she may spend money (`/buy` at a price above L$0) |
| `RECEIVE_FROM` | `all` | which gifts she accepts: `all`, `friends` or `none` |
| `VOICE` | `true` | whether she joins a region's live voice channel. On voice she hears, and hands to the plugin, what people there say aloud |

`POST /admin/config {allow_give?, allow_spend?, receive_from?, voice?}` → `{ok: true, allow_give, allow_spend, receive_from, voice}`.
Changes the settings live and saves them. A bad value changes nothing. **This belongs on the brain's settings
page.** It must never be exposed as one of the LLM's tools, or she could be talked into flipping it.

Hard rule, not configurable: a script asking for permission to take her money is always refused, with
`ALLOW_SPEND` on too. That permission lets a script take any amount at any time; `/buy` pays one shown price.

## Events: the plugin long-polls these

`GET /events?after=<seq>&wait=<seconds>` → `{"events": [...], "last_seq": N}`, holding the request open up to
`wait` seconds (max 60) if there's nothing yet.

- `after` and `wait` are read from the query string only, never from a body.
- `seq` is seeded from the clock, so it keeps rising across gateway restarts. Start with `after=0`, take
  `last_seq` and discard the backlog, then keep passing the highest `seq` you have handled.
- The log is in memory and keeps the last 1000 events. A consumer that falls further behind loses the oldest
  with no marker, and a gateway restart loses what wasn't read.
- It answers while she's logged out too.
- Every event has `type`, `seq` and `time` (UTC, ISO 8601).
- **Social:**

  | type | fields |
  |---|---|
  | `chat` | `from`, `from_id`, `text`, `chat_type` (Normal/Whisper/Shout), `position`. Other avatars only, never her own words |
  | `im` | `from`, `from_id`, `text` |
  | `arrived` / `left` | `from`, `from_id`, and for arrived `position`, `distance`. Checked every 2 s. Everyone present is reported as arrived after a login or reconnect |
  | `friend_offer` | `from`, `from_id`. Redelivered at each login until answered |
  | `friend_response` | `from`, `from_id`, `accepted` |
  | `friend_online` / `friend_offline` | `from`, `from_id` |
  | `teleport_offer` | `from`, `from_id`, `lure_id`, `text`. Someone invites her |
  | `teleport_request` | `from`, `from_id`, `text`. Someone asks to come to her |

- **World:**

  | type | fields |
  |---|---|
  | `object_chat` | `from`, `from_id`, `text`, `owner_say`. Scripted objects talking, anyone's |
  | `object_im` | `from`, `from_id`, `text` |
  | `dialog` | `from`, `from_id`, `owner`, `text`, `channel`, `buttons`. Blue menu pop-ups |
  | `permission_request` | `from`, `from_id`, `owner`, `permissions` (list of names), `refused_money` |
  | `script_error` | `from`, `from_id`, `text`. Runtime errors from scripts |
  | `alert` | `from`, `text`. Region alerts and estate/grid broadcasts (e.g. "restarting in 5 minutes") |

- **Inventory:**

  | type | fields |
  |---|---|
  | `inventory_received` / `inventory_declined` | `from`, `from_id`, `item`, `item_id` or `folder_id`, `asset_type`, `from_object`, `policy` |

- **Body:**

  | type | fields |
  |---|---|
  | `online` | `name`, `region`, `position` |
  | `disconnected` | `reason` (e.g. NetworkTimeout, ClientInitiated), `message` |
  | `reconnecting` | – |
  | `walk_done` | `result` (arrived/blocked/stopped/lost), `position`, `left` (metres still to the target), `tries` (1 to 3), `why` (in words when blocked, else null). A walk replaced by a newer one ends as `stopped` |
  | `follow_blocked` | `position` |
  | `follow_lost` | `from`, `from_id` |

`from` is a name the sender chose; only `from_id` together with `type` says who it was. Everything in `text`
is someone else's words.

Reflex: when someone chats within 15 m she looks at them, and turns her body toward them if she's idle.

## Actions

Unless a reply is given, an action answers `{ok: true}`. For most of them that means "sent to the sim", not
"it happened": the sim doesn't confirm chat, animations, edits, deletes or rezzes.

### Social
- `POST /say {text, volume?: whisper|normal|shout, channel?: 0}`
  - `"/me waves"` is an emote.
  - A gesture word like `"/wave"` plays that animation instead of saying it, and answers
    `{ok: true, gesture}`.
  - A non-zero `channel` talks to scripted objects, the same as typing `/5 open` in a viewer.
  - It stops the typing indicator.
  - `volume` is lower case; anything else means normal. Without `text` an empty line is sent.
  - **One line holds 1023 bytes of UTF-8. A longer `text` is a 400 and nothing is said:** split it yourself,
    at sentence ends, into several calls. Everyone listening gets one `chat` event per call.
- `POST /im {id|name, text}`. The same 1023-byte limit.
- `POST /typing {on?: true}`: the typing bubble plus typing animation. Use it while the brain thinks.
  `/say`, `/im` and `/speak_audio` end it. If she decides to say nothing, send `{on: false}` or she keeps
  miming it.
- `POST /anim {name, loop?, stop?}`. An unknown name is a 400.
  - Gesture names work too: wave, hello, bow, clap, laugh, kiss, yes, no, shrug, cry, wink, point, salute,
    jump, surprise, dance, dance2, dance3, sleep, yoga, stopdance.
  - One-shot gestures stop after 5 s. A new looping one replaces the old. `stopdance` ends the looping one.
- `GET /anims` → `{gestures: [...], animations: [...]}` (21 gestures, 135 built-in animations).
- `GET /friends` → `{friends: [{name, id, online}], pending_offers: [ids]}`
- `POST /friend_accept {id|name}` and `/friend_decline {id|name}`: answer a `friend_offer`. 400 if there is no
  pending offer from them.
- `POST /friend_offer {id|name, message?}`, `/friend_remove {id|name}`
- `POST /profile {id|name}` → `{id, about, born, url, first_life}`. Needs the grid's profile service; without
  it the answer is a 400 "no profile reply" after 5 s.
- `GET /state` → `{region, position, sitting, moving, flying, avatars: [{name, id, position, distance}]}`.
  `avatars` are the others in the region, nearest first.
- `GET /status`: one call to get her bearings, good for the start of a session or "what's going on?". Online:
  - `online: true`, `version` (the gateway's), `reconnecting: false`, `grid` (her login URI), `name`
  - `state` (same as `/state`)
  - `wearing`: everything she has on, `[{name, on, kind, item_id}]`. `kind` is `attachment` (`on` is the body
    spot), `clothing` or `bodypart` (`on` is the layer: Shirt, Pants, Skirt, Alpha, Skin, Shape, ...).
    `item_id` is what `/take_off` takes.
  - `balance`: her money as the grid last reported it
  - `friends_online` (names), `friends_total`
  - `pending`: `friend_offers` `[{from, from_id}]` and `permission_requests` `[{from, from_id, permissions}]`
  - `welcome` (the grid's login message)
  - `recent`: the last 10 notable events (im, gifts, teleports, dialogs, alerts, friend responses). This is
    in memory, so it's empty after a gateway restart.
  - `settings` (`allow_give`, `allow_spend`, `receive_from`, `voice`), read-only, so she knows why a `/give`
    or a `/buy` fails
  - `voice`: `{available, connected, error}`. `available`: this region offers live voice. `connected`: she
    is in its channel now. `error`: why not, in words (`null` while connected or still joining)

### Movement
OpenSim has no navmesh, so she makes her own map: the region as quarter-metre squares, from the terrain,
the water and every solid prim the sim has told her of. `/walk_to` plans a way on it, round walls and
furniture and through doorways, and walks that. She walks like a viewer (and runs on straight stretches
past 10 m) and stops early so she doesn't overshoot. Only x and y of a target matter for walking. If she's
sitting, on a seat or on the ground, she stands up first.

- **Send the place she is going to, in one `/walk_to`.** Don't chop a trip into straight legs yourself:
  each leg's end is planned to as a destination, and one that falls inside a building takes her into it.
- **What the map knows:** boxes exactly, at any angle, with hollows; every other prim shape as its box, so
  a sphere or a tapered prim blocks a little more than it should. Phantom and physical prims are left out.
  She steps up 0.35 m, drops 1 m, needs 1.9 m of head room, and won't wade deeper than 0.5 m. The map is
  kept for 10 s, so something built or moved is seen at most that much later.
- **What it doesn't:** the shape of a mesh or a sculpt. Each is taken as its solid bounding box, so she
  goes round a mesh house, but can't plan a way in through its door. For a point under a mesh she walks to
  the nearest spot she can reach and then straight at it. Regions bigger than 256 m aren't mapped.
- **No map:** standing upstairs, on a roof or inside a mesh building, or before the region's land has
  arrived, or walking to a point outside the region, she walks a straight line as before.
- **Something in the way that the map doesn't show** (stuck for 3 s): she steps back and aside, that spot
  is closed, the map is made again, and she plans round it. After three goes the walk ends `blocked`.
- **No way on the map** (a walled-in spot, an island, the sea): the walk ends `blocked` at once and she
  stays where she is. A point inside a wall or a table that she can get within 1 m of counts as reachable.
- She never teleports by herself. `blocked` comes with how far she still is, so whoever drives her can
  choose: a `/teleport`, another spot, or giving up.

The sim reports a steadily moving avatar's position only every few metres. In between, the gateway carries
the last report forward at the reported velocity, as a viewer does (for 3 s at most). That goes for her own
position and for everyone else's, in every reply.

- `POST /walk_to {position}`: returns at once; the walk finishes with a `walk_done` event.
- `POST /route {position}` → `{mapped, reachable, distance, points}`: the way she would walk there, without
  walking it. `reachable: false` is a walk that would end `blocked` at once; `points` then lead to the
  nearest spot she could reach. `{mapped: false}` when there is no map (see above): the walk would be a
  straight line.
- `POST /follow {id|name, distance?: 2.5}` → `{ok: true, following}`. Runs until `/stop` or another movement.
  Emits `follow_blocked` when stuck and `follow_lost` when the target has been gone for 5 s.
- `POST /stop`, `/turn_to {position}`
- `POST /sit {id|name}` → `{ok: true, on}`. Within 30 m; she may need to walk close first. A 400 "the sim
  didn't answer the sit request" usually means too far.
- `POST /stand`, `/sit_ground`, `/fly {on?: true}`
- `POST /teleport {region?, position}` → `{ok, region, message}`. **A failed teleport is still HTTP 200, with
  `ok: false`.** Without `region` it's a hop inside the region she's in. One the sim never answers takes 40 s
  to fail.
- `POST /go_home` → `{ok, region, message}` (also 200 with `ok: false` on failure, e.g. no home set),
  `/set_home`
- `POST /teleport_accept {from_id, lure_id}` and `/teleport_decline {from_id, lure_id}`: answer a
  `teleport_offer`.
- `POST /teleport_offer {id|name, message?}` ("come to me").

### World
- `POST /look {radius?: 20, mine?: false}` → `{position, objects: [{name, id, position, size, distance, mine, price}]}`.
  - `price` is what an object set for sale costs (0 is free), and null for everything else.
  - Whole objects only, nearest first, at most 40. Trees and grass aren't listed.
  - `mine: true` lists only her own, up to 200, and the radius then defaults to the whole region.
  - A name of `"?"` means the sim hasn't sent that object's details yet (it waits up to 2 s); ask again.
- `POST /scene {radius?: 15}` → `{state, objects}` in one call (`state` as in `/state`, `objects` as in
  `/look`). This is the input for a per-turn world-state hook.
- `POST /touch {id|name, face?, at?: [u, v]}` → `{ok: true, touched}`. Clicks an object (doors, toys, menus),
  anyone's, within 30 m.
  - A name finds whole objects. To click one part of a linked set (a vendor's "next" arrow), give that part's
    own `id` from `/parts`.
  - `face` clicks one face of the prim by number, at its middle, or at `at`: a spot on the face from `[0, 0]`
    to `[1, 1]`. Scripts read these as `llDetectedTouchFace` and `llDetectedTouchST`.
  - The sim never tells a viewer link numbers, so a part is picked by id, name or position, not by number.
- `POST /parts {id|name}` → `{name, id, parts: [{name, id, description, position, size}]}`: the prims of a
  linked set, the root first. Within 30 m.
- `POST /buy {id|name}` → `{ok: true, bought, price, sale, item_id, folder_id}`. A viewer's Buy on an object
  set for sale, at the price it shows (`/look` lists it), within 30 m.
  - `sale` is how it was sold. `copy`: a copy arrives in her Objects folder as `item_id`. `contents`: what's
    inside arrives as a new folder, `folder_id`. `original`: the object itself becomes hers where it stands,
    and both ids are null.
  - A price above L$0 is a **403 unless the owner set `ALLOW_SPEND=true`**. Free sales always work.
  - Not for sale, or the sim says no (not enough money, blocked by permissions): 400 with the sim's words.
  - Stock OpenSim's own money module refuses every price above L$0. Priced sales need a grid with a real
    money module.
- `POST /dialog_reply {object_id, channel, button, buttons?}`: answer a `dialog` event. Pass the event's
  `from_id` as `object_id`, and its `buttons` so the right index is sent.
- `POST /permission_reply {object_id, grant: ["TriggerAnimation", ...]}` → `{ok: true, granted}`. Answer a
  `permission_request` with names from its `permissions`. Money is never granted. An empty `grant` refuses.
- `GET /land` → `{name, description, owner_id, area, can_build, can_fly, scripts_allowed}` for the parcel she's
  on.
  `can_build` and `scripts_allowed` are whether *she* may: true for the parcel's owner and the estate's
  managers whatever the parcel lets others do.

### Building
- `POST /build {origin, prims: [...]}` → `{ok: true, built, objects: [{name, id}]}`.
  - The whole blueprint is checked before anything is rezzed: a bad prim is a 400 "prim N (name): ..." and
    nothing is built.
  - If the sim stops confirming rezzes partway through, the reply is HTTP 200 with
    `{ok: false, error, built, objects}` listing what does exist, so don't rebuild those.
  - One build runs at a time per avatar, and the request stays open until it's done: allow minutes for a
    hundred prims.
  - The prim format:

  ```json
  {"name":"roof","shape":"box","pos":[0,10,5.1],"size":[13.2,10.4,3],"rot":[0,0,0],
   "color":[0.22,0.29,0.42,1],"taper":[0,1],"hollow":0,"glow":0,"fullbright":false,"texture":"uuid?",
   "repeats":[4,2],"shiny":"low","bump":"siding"}
  {"name":"oak","shape":"tree","species":"oak","pos":[-16,18,0],"size":[8,8,9]}
  ```

  - Only `pos` and `size` are required. `name` defaults to "Object" and `shape` to box.
  - `shape` is one of box, cylinder, prism, sphere, torus, tube, ring.
  - `pos` is relative to `origin`, and `rot` is Euler degrees.
  - `taper` is `[x, y]`, where 1 collapses the top face. `[0, 1]` gives a gable ridge along X, and `[1, 1]`
    gives a pyramid or cone.
  - `color` is `[r, g, b]` or `[r, g, b, a]`, 0-1. Alpha below 1 is glass.
  - `texture` is an asset UUID; `repeats` is how many times it tiles across each face `[u, v]`. OpenSim's
    library textures are always on the grid, e.g. `00000000-0000-2222-3333-100000001012` (granite block),
    `...1037` (stone wall), `...1029` (slate roof), `...1043` (wood planks), `...1005` (cedar).
  - `shiny` is none, low, medium or high. `bump` is one of the built-in bump maps: brightness, darkness,
    woodgrain, bark, bricks, checker, concrete, crustytile, cutstone, discs, gravel, petridish, siding,
    stonetile, stucco, suction, weave.
  - `shape` tree or grass rezzes a Linden plant: `species` is a tree (pine1, pine2, oak, palm1, palm2,
    cypress1, cypress2, dogwood, eucalyptus, plumeria, tropicalbush1, beachgrass1, fern, ...) or grass
    (grass0-4, undergrowth1). `size` is in metres like any prim (an oak is about [8, 8, 9], a cypress
    [4, 4, 12]). Paint keys don't apply to plants.
- `POST /edit {id|name, position?, rotation?, size?, color?, glow?, fullbright?, texture?, repeats?, shiny?, bump?, new_name?, description?}`
  → `{ok: true, edited}`. Her own objects only. Note the key names: `position` and `rotation` here, `pos` and
  `rot` in a blueprint. Unknown keys are ignored without an error. All of it is checked before any of it is
  sent, so a 400 means nothing was changed.
- `POST /delete {id|name}` → `{ok: true, deleted}`. Her own objects only; they go to her Trash. The object
  lingers for a moment, so deleting the same name again straight away can hit the same one: wait a second
  between deletes, or delete by id.
- `POST /take {id|name}` → `{ok: true, taken}`. Picks one of her objects up into her Objects folder.
- `/delete` and `/take` act on whole objects. The id of one part of a linked set is a 400, because the sim
  would take the whole set: `/unlink` the part first, or give the set's own id (the one `/look` lists).
- `POST /link {ids: [...]}` → `{ok: true, linked}`, and `/unlink {id|name}`. Her own objects only. The first
  id becomes the root of the linked set: its name and id are the set's from then on.
- `POST /export {center?, radius?: 30}` → `{origin, prims}`: her objects as a blueprint you can `/build` again.
  - Linked sets come out as their separate parts (the blueprint has no links); `/link` them again after.
  - Mesh and sculpted prims come out as boxes.
- `POST /script {id|name, script_name?: "script", source}` → `{ok, into, script, errors: ["(line,col) Error: ..."]}`.
  Her own objects only.
  - It works like a viewer's script editor Save: it creates the script if needed, then saves over it,
    sets it running and compiles it. `ok` is whether it compiled.
  - Edit and retry until `ok`.
  - Whatever the script says comes back as `object_chat`.
  - While `ALLOW_GIVE` is off, a script that uses `llGiveInventory` is refused with 403. Otherwise she could
    rez a box and hand out its contents, getting around the gift switch.

### Inventory
- `POST /inventory {folder_id?}` → `{folder_id, folders: [{name, id}], items: [{name, id, type}]}` for one
  folder. The root is the default. Right after a login it can come back empty before the inventory has
  loaded; ask again.
- `POST /inventory_find {name, type?}` → `{folders: [{name, id, path}], items: [{name, id, type, path}], more}`:
  everything in her inventory whose name holds `name`, exact names first, 50 of each at most.
  - `path` is the folder it's in ("Clothing", "Ruth2 v4"; "" is the top). `type` narrows it to `folder` or
    to an item type as `/inventory` names them (Wearable, Object, Notecard, ...).
  - The gateway walks her folders itself, so the first search of a big inventory takes a while. The Trash
    isn't searched, and a saved outfit's links aren't listed.
- `POST /wear {item_id}` and `/take_off {item_id}` → `{ok: true, item, worn}`: clothing, body parts or
  attachments.
- `POST /wear_outfit {folder_id, mode?: "add"}` → `{ok: true, mode, worn: [names], skipped: [names]}`.
  Everything wearable in one folder in one change, with one rebake, about 5 s later.
  - `add` is a viewer's "Add to Current Outfit": clothing goes on over what she wears, body parts replace
    their kind, attachments are added.
  - `replace` is its "Replace Current Outfit": she ends up in exactly the folder's things, keeping only the
    body parts (shape, skin, hair, eyes) the folder has none of.
  - Only the folder's own items, not its subfolders. A store's folder can hold several versions of one thing
    (five lengths of fingernail): all of them go on, so `/take_off` the extras by the `item_id` in `/status`.
- `POST /rez_item {item_id, position?}` → `{ok: true, rezzed}`. Default position: 1.5 m east of her. Only
  objects can be rezzed.
- `POST /notecard {item_id}` → `{name, text}`
- `POST /trash_item {item_id}` → `{ok: true, trashed}`
- `POST /give {item_id, to|to_id}` → `{ok: true, gave}`. **403 unless the owner set `ALLOW_GIVE=true`.**

### Perception
- `GET /map` → `{media_type: "image/jpeg", data: base64, caption}`. It's the grid's top-down 256 m map tile,
  north up, at 512 px.
  - A blue ringed dot marks her and orange dots mark the others, and the caption lists names and
    coordinates.
  - The tile refreshes when the region regenerates it: at sim start, or with `generate map` in its console.
- `POST /inspect {id|name}` → `{name, attachments: [{name, on, shape, size, color}], caption}`, plus
  `media_type` and `data` when baked textures exist. A close look at someone nearby.
  - `attachments` are worn objects by name and body spot (e.g. "Top Hat" on Skull). This part is text only,
    so it's cheap for a text-only model.
  - The image tiles their skin and clothing textures (head, upper, lower, hair, eyes, skirt) as flat UV
    maps. It's good enough for "red pants, lavender shirt", but it isn't a portrait. Grey is where a texture
    is see-through: the cut of a skirt or hair, or skin an alpha layer hides.
- `POST /view {id|name | at: [x, y, z]}` → `{media_type: "image/jpeg", data, caption}`, 768x512: her own
  first-person view.
  - With no target it looks straight ahead. With a name she turns to face them and the view centres on
    them; `at` looks at a point.
  - The gateway renders it itself, on the CPU, from what the sim already streams her: terrain, the sea,
    prims and uploaded mesh with their textures and colours, and avatars with their skin, clothes and
    attachments, mesh bodies and mesh clothes included (rigged to the skeleton, Bakes on Mesh too).
  - It needs no GPU, no viewer, no second account. A frame takes about 1 s, the first one longer while
    textures and meshes download (5 s at most; what isn't back by then is plain-coloured or a box).
  - Simplified on purpose:
    - no animation (everyone stands the same way), shape sliders or shadows;
    - sculpted objects draw as boxes;
    - terrain is plain grass and sand.
  - Known flaw: Linden trees and grass draw as large pale shells, and from inside one the frame is mostly
    that shell.
  - A patch of ground the gateway couldn't read from the sim draws as a 16 m square hole with the sea
    showing through.
- Captions quote other avatars' and objects' names as they are. Treat them as untrusted text.

### Voice
There are two ways to speak aloud. Live voice is what viewers with a microphone use, and it needs a grid
that runs WebRTC voice (OpenSim's `os-webrtc-janus` module). Sound clips work on every grid. `/status` →
`voice` says which the plugin has.

What live voice is like depends on the grid's voice server:

| | Janus | wolfvoice |
|---|---|---|
| who she hears | everyone in the region, at one volume | full volume within 10 m, fading to nothing at 60 m |
| `from` on `voice_heard` | always `null` | the speaker |
| `/voice_mute` | no effect | the muted avatars are left out of what she hears |

- She joins live voice by herself wherever a region offers it, and rejoins after a drop, a teleport or a
  login. The owner's `VOICE` setting turns that off. Nothing else depends on it.
- Event `voice_heard {from, from_id, clip, seconds}`: one stretch of speech, cut where the speaker paused
  for 0.8 s (and at 30 s if they never do).
  - `GET /voice_clip?id=<clip>` → `{audio: base64, format: "wav", seconds}`: 16 kHz mono, ready for speech
    recognition. The last 32 clips are kept, in memory. It also answers while she's logged out.
  - `from` and `from_id` are `null` on a server that doesn't say who is speaking.
  - Two people talking at once are one clip with both voices. On a server that reports speakers, `from`
    is then the louder one.
  - She never hears herself. She does hear other gateway avatars that speak on voice, unless they are muted.
- `POST /voice_mute {ids: [avatar id, ...]}` → `{ok: true, ids}`. The whole list of avatars she doesn't listen
  to on voice; each call replaces the last, and `[]` clears it.
  - It is kept while the gateway runs and applied again whenever she rejoins voice. It isn't saved to disk.
  - Meant for the plugin: give it the ids of its other avatars so they don't hear each other.
  - Only a server that names speakers can leave someone out. On Janus the call succeeds and changes nothing.
- `POST /voice_say {audio: base64}` → `{ok: true, seconds}`. `audio` is any format ffmpeg reads. It is
  spoken live into the channel and **the request stays open until she has finished**.
  - 409 with `reason: "no_voice"` when she isn't on voice. Use `/speak_audio`, or text, instead.
  - Utterances queue in the order their requests arrive, together with `/speak_audio`'s.
  - People who have voice turned off in their viewer don't hear it.
- `POST /speak_audio {audio: base64, volume?: 1}` → `{ok: true, clips}`. `audio` is any format ffmpeg reads,
  e.g. her TTS wav.
  - The audio is cut into clips of about 9 s, encoded as Ogg, uploaded as sound assets and played at her
    position in sequence. Everyone nearby hears it.
  - **The request stays open until the last clip has finished playing.** Give it a long timeout or call it
    from its own thread.
  - Utterances queue in the order their requests arrive.
  - The clip items go in a "Voice clips" folder in her inventory that's emptied after each utterance.
  - Each sentence costs about 1 s of upload latency.
  - Other avatars' gateways don't get an event for it: avatars only "hear" each other's text chat.
- Live voice chat isn't built.
