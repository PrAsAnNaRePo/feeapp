# FeeLink web

Next.js admin app + the public pay page parents open from WhatsApp.

```bash
cp .env.example .env.local   # NEXT_PUBLIC_API_URL, default http://localhost:8000
pnpm install
pnpm dev                     # http://localhost:3000
pnpm api:types               # regenerate src/lib/api-schema.d.ts after backend API changes
```

No Postgres yet? Run the API on SQLite: `cd ../backend && uv run python -m scripts.dev_sqlite`.

## Notes

- Money is paise from the API; format with `money()` from `src/lib/format.ts`.
- Filters live in the URL (`src/lib/url-state.ts`), so refresh and shared links keep them.
- Dialogs are native `<dialog>`, mounted only while open.
- Design: one ink, one ledger green (`--color-accent`), one warning tone. Sentient
  (Fontshare, self-hosted) for titles only; system UI font for everything else.
