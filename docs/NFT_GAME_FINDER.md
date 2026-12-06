# NFT & Game Finder (added 5 Dec 2026)

A new member page at `/app/nft-games`, in the ₹2,000 plan and up. The plan is one line: `plans.py` → `FEATURE_MIN["nftgames"]`
(and `features.js` → `nftgames.plan` for the lock card text).

## What members see

**Games tab**
- Each game: type of game, chain, where it runs (phone, computer, browser), cost to start (free, needs an NFT, needs tokens).
- The game coin's live price in rupees.
- Two checks: Coin X-Ray on the coin, and on the site. A site that is the coin's own website on CoinGecko shows "Verified official site".
- How you earn, a risk note, and steps to start that the member ticks off.
- Below the list: today's biggest gaming coins by size, in rupees.

**NFTs tab**
- Each collection: chain, marketplace, what holders get, a risk note, X-Ray of the link.
- The floor (cheapest one on sale) in its coin and in rupees.
  - Solana collection with a Magic Eden symbol: live from Magic Eden, with how many are on sale and the week's trading.
  - Anything else: the floor the team typed in, marked "typed in by our team".
- Below the list: "Trending on Magic Eden today" (only when Magic Eden sends rows).

**Both tabs:** a one-line warning on top, safety tips under the list, and the ASCI line at the bottom.

**Safety rule:** if X-Ray calls a link a likely scam, members get no button to it. The card says the link was removed.

## What the team does

- **Admin › NFT & Games.** Two lists: Games and NFT collections. Add, edit, hide, delete.
- An empty list shows **"Load the starter list"**: 8 games (Pixels, Axie Infinity, The Sandbox, Gods Unchained,
  Illuvium, Big Time, Decentraland, Splinterlands) and 10 collections (Mad Lads, Solana Monkey Business, Claynosaurz,
  Pixels Farm Land, Okay Bears, Famous Fox Federation, DeGods, y00ts, Solana Monkey Business Gen3, Pudgy Penguins). The
  5 games and 6 collections added on 6 Dec were checked that day: coin and official site on CoinGecko, Solana floors live
  on Magic Eden. The text is a careful summary, not checked line by line with each
  project. Read every entry once before members see it.
- For a Solana collection, fill in the **Magic Eden symbol** (the last part of its Magic Eden address) to get a live floor.
- Every entry is X-Rayed when it is saved, and again every day at 6:30 am (job "NFT & Game Finder: X-Ray every game and collection again").

## Data sources

| What | From | Cache |
|---|---|---|
| Game coin prices, rupee rate | the same price sources as the rest of the app | 1 minute |
| Top gaming coins | CoinGecko `coins/markets?category=gaming`, one call | 15 minutes, last good copy kept 6 hours |
| NFT floors | Magic Eden `GET /v2/collections/{symbol}/stats` | 10 minutes |
| Trending collections | Magic Eden `GET /v2/marketplace/popular_collections?timeRange=1d` | 15 minutes |

Magic Eden can be switched off in two places: Admin › Features › "Magic Eden live data", or `MAGICEDEN_MODE=off` on the server.
Off, or not answering: the lists still show, with the typed-in floors, and the trending block is hidden.

## Checked and not checked

- **Checked from outside on 5 Dec 2026:** the stats call answers for `mad_lads`, `solana_monkey_business` and `claynosaurz`, with
  prices in lamports (1 SOL = 1,000,000,000).
- **Empty that day:** the popular-collections call answered an empty list for 1 day and 7 days. So the trending block may not
  show on the live server until Magic Eden sends rows again.
- **Not checked:** nothing was called from the live server, and CoinGecko's gaming list could not be reached from the build
  machine. Open the page once on the live server and look for prices on both tabs.

## Files

- Backend: `features/nftgames.py` (new), `market/__init__.py` + `market/live.py` + `market/fake.py` (gaming coins),
  `plans.py`, `core/vendors.py`, `core/flags.py`, `server.py`, `admin/routes.py`, `jobs/registry.py`, `growth/events.py`,
  `seed.py`, `indexes.py`, `features/xray.py` (tensor.trade is a known marketplace; rules version 9).
- Frontend: `pages/NftGames.jsx` (new), `admin/NftGames.jsx` (new), `App.js`, `components/AppShell.jsx`, `lib/features.js`,
  `admin/AdminApp.jsx`, `admin/Airdrops.jsx` (step editor exported), `pages/Landing.jsx`.
- Tests: `tests/test_nftgames.py` (11 tests). Full suite: 388 pass.
