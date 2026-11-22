# Aset Virtual Office

## /tiles
Tile 32x32 (Tiled-compatible). `src/game/map.ts` memetakan `TILESET[].id` (gid)
ke file di folder ini. Saat ini tile dirender sebagai glyph + warna dari
`TILESET`. Untuk pakai PNG: ganti `renderTiles()` di `Scene.tsx` dengan
`<img src={`/assets/tiles/${gid}.png`}>`; id sudah selaras dengan `TILESET`.

## /sprites
Sprite agent (idle/walk 4 arah/working/thinking) dan avatar Bos.
Saat ini agent memakai emoji + kotak warna. Ganti `agent-body` di `Scene.tsx`
dengan spritesheet: `/assets/sprites/${agentId}-${state}-${facing}.png`.

Ukuran referensi: karakter 16x24 atau 32x32, tile 32x32, palette 16-24 warna.
