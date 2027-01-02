# Show a camera on a case

A case can show a still from the camera nearest to what it is about, such as the one at the door that was left open. It shows nothing until you list a camera. Conn passes each picture on
to whoever looks at the case and keeps none.

## 1. Choose which cameras may show

Whoever can open a case can see its camera, so list only those you would show all of them. Leave out the ones inside a home unless everyone there agrees.

!!! warning "Who can look"
    A Conn without `sign_in` and without `http.token` shows a case, and so its camera, to anyone who can reach it. [Sign people in](sign-in.md) first if that is more people than should see
    the picture.

## 2. Say in Lattice what it sees

The camera has to be a thing in Lattice. Conn goes up from what the case is about, through where that is, and takes the first place that a listed camera shows:

- **What it `sees`**, where Lattice has that relation from the camera to a door, a room or a machine. Then that alone counts, and not where the camera hangs. This is the one to use for a
  camera outside.
- **Where it is**, without one: a camera in the hall is near whatever is in the hall. Being in the same house or at the same field isn't near.

Without a `sees`, every hierarchy counts, except one that says `contains: false`, such as flow, unless the config's `hierarchies` names those to use. Name only the one of places, such as `[location]`: two things on the same hub or access point can be
rooms apart.

To say what one `sees`, send Lattice the camera and the thing by ids that they have there already. For a doorbell camera that looks out from the front door:

```bash
curl -X POST http://lattice.local:8095/api/ns/home/sync -H "Authorization: Bearer $LATTICE_TOKEN" -H "Content-Type: application/json" -d '
{"sources": [{"source": "cameras",
  "records": [
    {"key": "doorbell", "kind": "entity", "name": "lake/Doorbell", "identifiers": {"ha_entity": "lake/camera.doorbell"}},
    {"key": "front door", "kind": "device", "name": "lake/Front door", "identifiers": {"ha_device": "lake/<the door sensor>"}}],
  "relations": [{"type": "sees", "from": "cameras:doorbell", "to": "cameras:front door"}]}]}'
```

Name a device and not one reading of it, so that a case about any of its readings finds the camera. Send every camera in one go: what you send takes the place of what was there.

!!! note "When Lattice says that `sees` is not in the ontology"
    A namespace whose ontology is strict takes only the relations it names. Add this one under its `relations`, load the ontology again, and then send the request above:

    ```yaml
    sees: {label: Sees, description: What is in a camera's picture, from: [entity], to: [device, area]}
    ```

    `entity`, `device` and `area` are the kinds of a home's camera and of what it sees. Use your own. The homes' ontology in Relay's repo has had it since January 2027, so there you only load it again.

Once one camera `sees` an area, say the same of every other camera that should show there. What a camera `sees` is nearer than where one hangs, so a doorbell that `sees` the front yard would
otherwise show there alone, and not the front yard's own camera. Both show once both see it.

A namespace whose relation has another name says so with `sees` on the camera below. Up to three show when they are as near.

## 3. Name it in the config

```yaml
cameras:
  - name: Driveway
    entity: ha_entity=lake/camera.driveway     # the camera in Lattice, a reference or id
    namespace: home
    still: http://homeassistant.local:8123/api/camera_proxy/camera.driveway
    token: "${CAMERA_TOKEN}"
    then: "http://frigate.local:5000/api/driveway/recordings/{time}/snapshot.jpg"
    live: https://cameras.example.net/driveway
```

| Key | Means |
|---|---|
| `still` | Where its picture from now is: a JPEG, PNG or WebP of at most 10 MB. Conn waits 10 seconds |
| `then` | Where a recorder has its picture from `{time}`, in Unix seconds. Leave it out when nothing records, and the case only offers one from now |
| `token` | Sent to both as a bearer token. Home Assistant's are long-lived access tokens: make one for a user of its own who isn't an administrator |
| `live` | Where a person sees it live. The browser goes there by itself, with that person's own sign-in |
| `page` | `true`: the camera's own page (`/m/#/thing/<id>`) has its picture from now too, whether or not anything is wrong. False by default, and then only a case near it shows one |

`${NAME}` in an address is read from the environment too. A camera with one that isn't set is left out, and the log says so.

The addresses above are [Home Assistant's](https://developers.home-assistant.io/docs/api/rest/) and
[Frigate's](https://docs.frigate.video/integrations/api/get-snapshot-from-recording-camera-name-recordings-frame-time-snapshot-format-get/). How long a picture from then is there is the recorder's setting.

## 4. Try it

Open a case about something the camera sees, on the phone's page. When **Nearest camera** isn't there, ask Conn:

```bash
curl -H "Authorization: Bearer $CONN_TOKEN" http://conn.local:8090/api/case/<id>/cameras
```

An empty list means that no listed camera is near, and the log names any that Lattice doesn't know. Where people sign in, the shared token can't ask this: open the address in a browser that is
signed in.

Conn's MCP server has no pictures, so no agent or model gets one from Conn.
