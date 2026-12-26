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

Open a case link on the phone: it goes through Pocket ID and comes back to the case, with your name in the header.

## Ask only for what changes equipment

A sign-in goes through the provider, often over the internet, and lasts about an hour. An alarm shouldn't wait for either. With
`only_for`, only what a person does at the neighbors it names takes a sign-in:

```yaml
sign_in:
  # as above
  only_for: [helm]
neighbors:
  helm: {url: "http://helm.local:8102", token: "${CONN_HELM_TOKEN}", sign_in: true}
```

Asking for a command, approving, rejecting, withdrawing, pausing and lifting a pause then take a signed-in person, and Helm checks that
sign-in itself. So does handing work over, because the commands that wait go along. The phone says so, goes through the provider and comes back to
the same thing.

Everything else is as open as [without sign-in](#sign-people-in): **whoever reaches Conn is the `viewer`** for cases, alarms, processes, page
rules, how the `viewer` is reached and questions to Seer. They can't be anyone else without a sign-in, so make `viewer` the name that person signs in with. The terminal console is served at `/`
too, and does [what it may without a token](../reference/console.md#in-the-browser). So use this where one person's Conn is on a private
network, or behind [a proxy that signs people in](outside.md), and not where several people answer cases. It must name every neighbor with
`sign_in: true`, and it can't be used with `http.token`, so there is no shared token.

## What to know

- **Conn stores nothing.** The provider's signed token is kept in a cookie the page's scripts can't read. It lasts as long
  as the provider made it last, an hour with Pocket ID. Then the page goes back through the provider, which asks for
  a passkey only if it has forgotten you too.
- **The shared token only reads** once sign-in is on. Agents and wall screens keep using it.
- **Actions are only taken from the page at `url`.** Opened at another address, such as the machine's IP, Conn sends you to
  `url` when you sign in.
- **Use HTTPS** anywhere but a private network. Conn marks its cookie `Secure` when `url` starts with `https://`.
- **A person in very many groups** can have a token too big for a cookie. Have the provider send only the groups Ops OS
  uses.
