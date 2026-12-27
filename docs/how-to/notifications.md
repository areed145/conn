# Get notifications from Conn

Conn's phone page can show pages as notifications, on an iPhone's Home Screen or in a browser, with no other app. Tapping one
opens its case. [Relay](https://areed145.github.io/relay/how-to/page-people/#conn) sends them, through whoever makes the browser,
and keeps where to send them. Conn keeps nothing.

## Set it up once

1. Give Conn an `https` address, such as [one that works from outside](outside.md). Browsers allow notifications nowhere else.
2. Offer the `webpush` channel in Relay, with its key. Until Relay has a key, Conn doesn't offer it.

## Turn them on, on each device

1. Open Conn's `/m/` at its `https` address. **On an iPhone or iPad, add it to the Home Screen first:** in Safari, tap **Share**, then
   **Add to Home Screen**. Open Conn from that icon and sign in there.
2. Go to **How to reach me**. Under **Add a way**, choose **Conn**, tap **Turn on notifications on this device**, and allow them.
3. Tap **Send a test** on its card. When it arrives, tap it. Conn then says pages reach you there.
4. Your other ways still get every page. Remove one once you trust this.

## Answer one

Tap it. Conn opens on the case, and while nobody has answered it, what to do comes up over it with the choices: **Accept**, **False alarm** or
**Part of another**, which lists the other open cases, those that opened nearest to this one first. **See the case first** puts them back in their place on the page.

Chrome and Edge on a computer or Android also show **Accept** and **False alarm** on the notification. Accept is done there and then; if it can't be, the case
opens and says so. False alarm
opens Conn, to say what it was. iPhones and iPads show no buttons on these notifications. There are none on a quiet one, nor when Conn can't be asked
if the case still waits: the sign-in ran out, or a `CONN_TOKEN` is set. Nor are there any while the site that works the case can't be reached.

## What to expect

- **A new page about the same case takes the place of the one before.** One that only says more, or that it cleared, makes no sound.
- **It is an ordinary notification.** The phone's settings for Conn decide its sound, and a Focus or the mute switch silences it.
  Someone who has to be woken needs another way too.
- **It arrives wherever the phone has internet.** Opening the case needs Conn to be reachable.
- **When a sign-in in front of Conn ran out,** notifications still arrive with their words. Tapping one asks for the sign-in, then
  opens the case, if you sign in within ten minutes.
- **When they stop,** the card says why. If they were turned off in the device's settings, allow them there. Then choose **Conn** under
  **Add a way** again on that device: it takes the place of the one that stopped.
  Removing Conn from the Home Screen turns them off too.
