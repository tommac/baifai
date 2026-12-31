Last updated: December 31, 2026

This policy covers the website at `baifai.dev` and the public documentation server at `https://baifai.dev/mcp`. You can use both without an account, and neither asks for personal information. It also covers the optional accounts at `account.baifai.dev`, which are only for uploading programs to the [code library](https://baifai.dev/library/). There are no ads, analytics or tracking cookies.

## The website

Site search runs in your browser. It downloads an index of the documentation, and your search words are not sent to us.

If you switch between the light and dark themes, your browser saves that choice in local storage under `baifai-theme`. It stays on your device, and you can remove it by clearing this site's data.

## The MCP documentation server

When you or your AI client calls the server, it receives:

- the search words sent to `search`
- the section ID sent to `fetch`, or the address sent to `resources/read`
- standard connection details, such as an IP address and request headers

The server uses these to answer the request. It does not save search words, section IDs or responses, and it does not use them to train AI models or build profiles. It only returns public documentation and does not pass your request to an AI provider or any other service.

Search words can still contain private information. Keep passwords, keys and personal details out of them. Your AI client and its provider handle your conversation under their own privacy policies.

## Accounts and uploads

You sign in with GitHub. We ask GitHub for your public profile only, not for your email address or your repositories, and we give the access back to GitHub as soon as we have read it. We never see your password.

To upload from GitHub, you give us a link to a public repository of your own. We then ask GitHub for what everybody can see there: who owns the repository, its license, its list of files and the file you choose. We do this without any access to your account.

We store:

- your GitHub user number and user name
- the times when you first and last signed in
- the programs you upload, with their category, the time, the result of the scan and the decision of the review
- the version of the [upload terms](https://account.baifai.dev/terms) that you accepted with each upload
- for a program from GitHub, the address of the file, which contains your user name
- how many GitHub links you looked up in the current hour, to limit them

A malware scan and a maintainer read every upload. An accepted program is published in the code library under the MIT License, where anyone can use it, also to train AI models. The published file does not name you unless you wrote your name into it.

Signing in sets two cookies for 30 days. One keeps you signed in. The other holds your GitHub user name, so that pages on `baifai.dev` can show it. A third one exists for up to ten minutes while you sign in. Signing out removes them.

You can remove an upload that hasn't been accepted, which deletes its source and its address on GitHub. Its name, its hash, the time and the version of the terms stay until you delete the account. You can also delete your account on its page. That deletes your number, your name and every upload that hasn't been accepted, and takes your name and the address on GitHub off the accepted ones. If we blocked an account for abuse, we keep its number and name so that the block holds. Backups of the database can hold deleted data for up to 30 days more.

### Emails

We send no email unless you ask for it. In your account you can ask for two kinds: how your uploads are doing, and news about BAIFAI. Both are off until you tick them. We don't take an address from GitHub or from a form. You write to us first, and we use the address that your message came from. We store your choice, that address and the time, and use them only for the kinds you asked for. Our emails go out through Amazon's mail service.

To stop, untick the choice in your account, or tell us in a reply. Your address is then removed from your account, as it is when you delete the account. The message you sent us stays in our mailbox until you ask us to delete it.

## Logs and hosting

We do not keep a log of page visits or documentation requests. The server handles IP addresses in memory to deliver responses and protect the service. It keeps running totals, such as the number of blocked connections, and a short security log of administrative changes. Neither records visitor IP addresses.

The site runs on Amazon Web Services in the United States. Amazon handles network traffic as our hosting provider under the [AWS Privacy Notice](https://aws.amazon.com/privacy/).

The accounts run on Cloudflare, which also stores their database. Cloudflare handles network traffic, including IP addresses, as our provider under the [Cloudflare Privacy Policy](https://www.cloudflare.com/privacypolicy/). We use the IP address only to limit how many requests come from one place in a minute, and do not store it.

## Sharing

We do not sell or share visitor information. GitHub learns that you signed in to BAIFAI, and which repository we looked up when you upload from there. Links to other sites, such as GitHub and certXiv, lead to services with their own policies. The separate Adamant server at `adamant.baifai.dev` is not covered by this policy.

## Changes and questions

We will update this page and its date if our practices change. To contact us, email [hello@baifai.dev](mailto:hello@baifai.dev) or [open an issue on GitHub](https://github.com/tommac/baifai/issues). Issues are public, so use email for anything private. If you write to us, we receive your address and your message, and use them to reply.
