# HTTP APIs

Load this to test an API that keeps records for several users. The usual tests send right input as one user and look at the answer to that same call. What they leave out, per kind of record:

1. Read a change back by a second call. An endpoint can echo its input and save nothing.
2. Every verb on an id that never existed and on one just deleted: a clear 4xx, never a 5xx.
3. No token, a spoiled token, and a good token of **another user**. A refused bad token says nothing about whose record it is.
4. A nested record under a parent of one's own: `GET /tasks/<mine>/comments/<yours>`. Servers check the parent and forget the child.
5. A field the caller may not set (owner, role, price), sent anyway, then read back.
6. One wrong value per class for each field, and text with a script in it, then every page that shows it.
7. What the API says about itself (a count, a link, its own documentation) against what it returns.
8. Each limit it promises: logins, calls, payload size. Send one more than allowed.

`TW api plan.json` does 1 to 6 against a running server. 7 and 8 are yours, and so are records without a create call. For broken input generated from an OpenAPI file, Schemathesis goes deeper; it does not know a second user.

## The plan

`TW api --example` prints one. Make two ordinary users first (no administrator) and put their tokens into the environment.

- `base`, `owner`, `other`: the server, and the headers of the two users. `${NAME}` is read from the environment, so no token stands in the file.
- `records`, one entry per kind: `create` and `body` are needed; `read`, `update` with `change`, `delete` and `list` as far as they exist. Calls are written `"PATCH /notes/{id}"`.
- `{n}` in a text of the body becomes a number, so that a record can be told from others in a list.
- `id`: where the answer holds the id (`note.id`), or `body.name` when the name is the id. Without it: `id` anywhere in the answer, then the Location header.
- `parent`: `{"owner": 11, "other": 12}` for nested records, `{parent}` in the calls. Point 4 is tried only with this, and whether the other user can make a record under the owner's parent.
- `locked`: fields the caller must not set, each with a value that would be wrong.
- `look`: a call that shows more than `read` does, such as the admin's list, to see a locked field there.
- `public`: calls that everybody may make (`["read", "list"]`; `create` for a form without a login).
- A body in a wrapper (`{"note": {...}}`) is written as the server wants it; the fields are the inner ones. `change` names a field that is no part of the id.
- `pages`: web pages that show the record (`/view/{id}`), for the script check.

The run makes its own records and deletes them. It writes, deletes and sends broken input, so it refuses any server but this computer; `--host NAME` allows a test server of yours. Use a scratch database.

## Reading the result

BUG (exit 1) is a fault by the plan. LEAD may be meant that way: a `DELETE` that says 200 for an id that never existed, a colour stored without its `#`. NOT CHECKED is no pass: say so in your report, and mend the plan where you can (`look`, a longer page of the list). Exit 2: no answer possible, for example when the other user cannot make a record either, since every refusal would then mean nothing.

Tried on real servers: [RESEARCH.md](../RESEARCH.md), R-20261231-1. Point 4 named the published comment fault of Vikunja 2.1.0 and was silent on 2.9.1, where it is repaired; so did the check of deletes with File Browser 2.45.0 and 2.45.1 (CVE-2025-64523).
