Last updated: December 24, 2026

This policy covers the website at `baifai.dev` and the public documentation server at `https://baifai.dev/mcp`. You can use both without an account, and neither asks for personal information. There are no ads, analytics or tracking cookies.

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

## Logs and hosting

We do not keep a log of page visits or documentation requests. The server handles IP addresses in memory to deliver responses and protect the service. It keeps running totals, such as the number of blocked connections, and a short security log of administrative changes. Neither records visitor IP addresses.

The site runs on Amazon Web Services in the United States. Amazon handles network traffic as our hosting provider under the [AWS Privacy Notice](https://aws.amazon.com/privacy/).

## Sharing

We do not sell or share visitor information. Links to other sites, such as GitHub and certXiv, lead to services with their own policies. The separate Adamant server at `adamant.baifai.dev` is not covered by this policy.

## Changes and questions

We will update this page and its date if our practices change. For questions, email [hello@baifai.dev](mailto:hello@baifai.dev) or [open an issue on GitHub](https://github.com/tommac/baifai/issues). Issues are public, so use email for anything private. If you write to us, we receive your address and your message, and use them to reply.
