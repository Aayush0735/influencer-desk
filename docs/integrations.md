# Integrations

Everything external sits behind an interface and has a simulated version. Credentials go in `backend/.env`. Restart the API after a change, then look
at **Settings → Integrations** to see what is on.

**None of the real integrations below has been run with live credentials.** Requests, errors and limits are tested against fake responses. Try each with
one record before relying on it.

## Claude

Set `ANTHROPIC_API_KEY` in `backend/.env`. With `AI_MODE=auto`, that is enough. `ANTHROPIC_MODEL` picks the model, `LLM_EFFORT` how much it thinks.

- The default, `claude-opus-5-6`, requires 30-day data retention. An organisation with zero data retention needs another model.
- **Calls:** one per brief, about two per influencer (content and message), and one per reply. A list of 500 means about 1,000 calls. Check current
  prices and try 20 people first. A smaller model costs less.
- Bios, captions and replies are sent to Anthropic. Tell your clients if your agreement with them requires it.
- If a request is refused by a safety check, Anthropic's fallback model answers. If that fails too, the offline rules do the item.

## Meta: profile data

`DATA_PROVIDERS=csv,meta`, `META_ACCESS_TOKEN`, `META_IG_USER_ID`

This uses [Business Discovery](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery).

| It can | It cannot |
|---|---|
| Read followers, posts, bio, recent captions, likes and comments of a **known Business or Creator username** | Search for influencers |
| | Read personal accounts |
| | Give audience data, location, email or phone |

To activate it:

1. Have an Instagram professional account linked to a Facebook Page.
2. Create an app at [developers.facebook.com](https://developers.facebook.com) and add the Instagram product.
3. Request `instagram_basic`, `instagram_manage_insights` and `pages_read_engagement`. Reading accounts you do not own needs Advanced Access, which
   means App Review and business verification.
4. Create a long-lived token and find the account's Instagram user id.

Engagement is calculated from up to 12 recent posts. Posts with hidden likes are left out. If all are hidden, engagement is *Unavailable*.

## Meta: messaging

`OUTREACH_PROVIDERS=meta`, `META_MESSAGING_TOKEN`, `META_MESSAGING_IG_ID`

This uses the [Instagram Messaging API](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api).

> Only the creator can start a conversation. The brand may answer within 24 hours of the creator's last message, with at most 1,000 bytes of text.

So the app never tries to send a first message through the API. It marks it *Manual required*: copy the text, send it from the brand's account, click
**I sent it myself**. Required permissions are `instagram_business_basic` and `instagram_business_manage_messages`. Meta says Standard Access is
enough for accounts you own or manage. Serving clients' accounts that you do not manage needs Advanced Access, which means App Review and
business verification.

### Receiving replies automatically

1. Set `META_APP_SECRET` and choose any random string for `META_WEBHOOK_VERIFY_TOKEN`.
2. In the Meta app, subscribe to `messages` with the address `https://your-domain/api/webhooks/instagram`. It must be public and use HTTPS.

Each request's signature is checked. Messages from people outside your campaigns are not stored.

## Data vendor

`DATA_PROVIDERS=csv,third_party`, `THIRD_PARTY_NAME`, `THIRD_PARTY_BASE_URL`, `THIRD_PARTY_API_KEY`, `THIRD_PARTY_MAPPING_FILE`

This is the route to real influencer search. The adapter works with a JSON REST API and needs a file that says where each value is. Copy
[`third_party_mapping.example.json`](../backend/third_party_mapping.example.json), which shows an invented API, and adjust it:

- `search.params`: the vendor's parameter name on the left, ours on the right: `niches`, `keywords`, `country`, `city`, `min_followers`,
  `max_followers`, `cursor`, `limit`
- `search.items`, `username`, `next_cursor`: where these are in the answer, with dots for nesting
- `profile.fields`: our name on the left, the vendor's path on the right. Leave out what the vendor does not supply.

Check that your contract allows using the data to contact people, and storing it.

## Simulated services

`DATA_PROVIDERS=csv,mock`, `OUTREACH_PROVIDERS=simulated` (the defaults)

60 fictional profiles. Some have missing values, suspicious numbers, a temporary rate limit, a missing profile, or text that tries to trick an AI. The
simulated sender refuses anyone who is not simulated. **Remove `mock` before working on real campaigns**, so that search returns no fictional people.

## Add your own

Implement `InfluencerDataProvider` ([base.py](../backend/app/providers/base.py)) or `OutreachProvider`
([outreach.py](../backend/app/integrations/outreach.py)) and register it. Raise the errors in
[errors.py](../backend/app/integrations/errors.py), and retries, limits and messages work without further code. Never return an estimated value: return
nothing, and the app shows it as unavailable.
