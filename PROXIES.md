# Optional proxy connections

For this personal-review workflow, start with your normal home connection. The app does not require a proxy. Adding one creates another dependency and does not prove that a review or login will be accepted.

If you need a separate network connection, compare a dedicated static ISP plan with the provider's shared pool. My preference would be a small dedicated plan for a consistent connection, subject to the provider supporting your use. This is a configuration recommendation, not a measured Google acceptance ranking.

## Provider comparison

Prices checked December 3, 2026 from the providers' own pages; taxes, availability and terms may change.

| Provider and official plan page | Advertised starting dedicated option | Assessment for a small personal setup |
| --- | --- | --- |
| [Decodo dedicated ISP](https://decodo.com/proxies/isp-proxies) | 3 IPs, $9.99/month plus applicable VAT | Lowest minimum spend among these three listed dedicated options. This is the plan I would investigate first if a proxy is needed. |
| [Oxylabs dedicated ISP](https://oxylabs.io/pricing/dedicated-isp-proxies) | $15/month Starter subscription; dedicated ISP listed at $3.30/IP, up to 4 IPs | Another small entry plan. Confirm allocation and billing in checkout; its subscription covers multiple products. |
| [Bright Data dedicated ISP](https://brightdata.com/pricing/proxy-network/isp-proxies) | 10 IPs, $35/month | More IPs and a larger minimum spend than this workflow needs initially. |

These are dedicated product prices. Cheaper shared-pool headlines are not equivalent. No provider was purchased or tested against Google during this work.

## What “clean” can and cannot mean

Dedicated normally describes exclusive use during your allocation. It does not establish that an address has never had a previous user. I could not verify a promise from these providers that any assigned IP will pass Google's checks or that a review will be published.

Before paying, get clear answers from the provider on current exclusive allocation, location availability, replacement/refund terms for an unusable address, and whether the intended authenticated Google use is supported. Provider restrictions and website moderation are separate questions. Do not treat marketing success percentages or a generic IP reputation score as a Google review acceptance test.

## Set up an endpoint

1. Obtain the HTTP or HTTPS endpoint and authentication information directly from the provider dashboard.
2. Open the app's Settings page and enter a short proxy name.
3. Enter the endpoint in the private endpoint field, for example `http://USERNAME:PASSWORD@HOST:PORT`. The placeholders here are not working credentials.
4. Add an account using that proxy name, then use Connect to sign in directly with Google.

The app accepts optional username/password authentication, explicit ports and HTTP(S) proxy schemes. SOCKS endpoints are not supported in this release. URL-encode reserved characters in credentials. Decoded @, colon and line-break characters are rejected.

A proxy applies to the account's automated Chrome session. The dashboard, Maps-link resolution and optional Gemini API request use the computer's normal network connection. The app is not a system-wide VPN.

The endpoint is held in the OS vault. During authenticated browser use, a temporary authentication extension is created in the protected account profile and cleaned up afterward. The browser keeps TLS certificate validation enabled; a connection requiring disabled certificate checks will fail.

For a provider or Google verification failure, inspect the failure and resolve it manually. No provider signup, payment, automatic rotation, CAPTCHA solving or block-retry loop is included.
