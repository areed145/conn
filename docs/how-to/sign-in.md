# Sign people in

Without sign-in, Conn shows the configured `viewer`'s work and sends actions in the name a request gives. That is fine on a
private network for one person. For approvals that matter, have people sign in: Conn then knows who is looking, and every
action goes to its owner as that person.

It works with any OpenID Connect provider. The steps are for [Pocket ID](https://pocket-id.org).

1. In Pocket ID, open **OIDC Clients** and add one named `Conn`, with the callback URL `<url>/login/callback`, where
   `<url>` is where people open Conn, such as `https://conn.example.net`.
2. Turn PKCE on for the client. Copy its client id and secret, and put the secret in Conn's environment.
3. Limit the client to the groups that may open Conn.
4. Add to Conn's config, and restart it:

    ```yaml
    sign_in:
      issuer: https://id.example.net
      client_id: "<client id>"
      client_secret: "${CONN_CLIENT_SECRET}"
      url: https://conn.example.net
    ```

5. Do the same on each owner that checks sign-ins, with this client id as its `audience`
   ([Helm](https://areed145.github.io/helm/how-to/sign-in/)), and mark it here, so that what a person
   reads and does there goes with their own sign-in in place of Conn's token:

    ```yaml
    neighbors:
      helm: {url: "http://helm.local:8102", token: "${CONN_HELM_TOKEN}", sign_in: true}
    ```

    To make alarms, a person needs a role that `sign_in.setup` names in both
    [Sigint](https://areed145.github.io/sigint/how-to/sign-in/) and
    [Dispatch](https://areed145.github.io/dispatch/how-to/sign-in/). Without it they can only save drafts.

Open a case link on the phone: it goes through Pocket ID and comes back to the case, with your name in the menu at the right of the header.

## People without a sign-in

Somebody the provider doesn't know, such as a person [made up for an exercise](https://areed145.github.io/dispatch/how-to/set-up-a-site/#a-project-that-isnt-real),
comes with a token of their own:

```yaml
http:
  callers:
    - {name: nora, token: "${NORA_TOKEN}", exercises: [northfield]}
```

`exercises` has the sites of the exercises they are made up for. Give it to everybody who isn't real: Conn then takes what they do to Dispatch and
Helm only, always with their own token, and shows them nothing but who is out. Dispatch and Helm need the same entry, with the same `exercises`, and
refuse them everything at any other site.

What they send with `Authorization: Bearer <token>` is theirs, and they can't act as anybody else. On each owner marked `sign_in: true`
here, make them a caller too, with the same token: Conn passes it on, and the owner decides what they may do. Give a name that no real
person signs in with.

## What to know

- **Conn stores nothing.** The provider's signed token is kept in a cookie the page's scripts can't read. It lasts as long
  as the provider made it last, an hour with Pocket ID. Then the page goes back through the provider, which asks for
  a passkey only if it has forgotten you too. What you tapped just then isn't sent, and the page says so when it is back.
- **Signing out** holds for the whole browser, at the address it is done at. Nothing signs in there until someone taps **Sign in**, and Conn asks the
  provider to check for a passkey again even if it still knows you (`prompt=login`). Pocket ID does that since
  [spring 2026](https://github.com/pocket-id/pocket-id/pull/1299), so update an older one. A provider that ignores it
  signs the last person in at that tap, so on a shared browser sign out of the provider too.
- **The terminal console** opens with the same sign-in, and acts as you. It
  [starts again](../reference/console.md#in-the-browser) when the hour is over.
- **The shared token only reads** once sign-in is on, and not how anybody is reached. Agents and wall screens keep using it.
- **Actions are only taken from the page at `url`.** Opened at another address, such as the machine's IP, Conn sends you to
  `url` when you sign in.
- **Use HTTPS** anywhere but a private network. Conn marks its cookie `Secure` when `url` starts with `https://`.
- **A person in very many groups** can have a token too big for a cookie. Have the provider send only the groups Ops OS
  uses.
