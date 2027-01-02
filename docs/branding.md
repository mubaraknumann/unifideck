# Branding guide

How to use the Unifideck name, logo and colours.

## The logo

A solid U holding a ball. The U stands for Unifideck: many stores, one library. The ball looks like a thumbstick in its socket.

| <img src="../assets/logo/unifideck-icon.svg" width="96" alt="Teal U with a coral ball on a cream rounded square"> | <img src="../assets/logo/unifideck-mark.svg" width="96" alt="Teal U with a coral ball, no background"> | <img src="../assets/logo/unifideck-mark-on-dark.svg" width="96" alt="Light teal U with a coral ball, no background"> |
|---|---|---|
| App icon | Logo for light backgrounds | Logo for dark backgrounds |

## Which file to use

| Where | File |
|---|---|
| App icons, store listings, profile pictures | [unifideck-icon.svg](../assets/logo/unifideck-icon.svg) |
| White or light pages | [unifideck-mark.svg](../assets/logo/unifideck-mark.svg) |
| Dark pages and screenshots of Steam | [unifideck-mark-on-dark.svg](../assets/logo/unifideck-mark-on-dark.svg) |
| Menus and notifications inside Steam | [UnifideckIcon.tsx](../src/components/shared/UnifideckIcon.tsx) |
| Anything that needs a PNG | [icon.png](../assets/icon.png) (256 x 256), or export one as shown below |

Inside Steam the logo has one colour. It takes the text colour, so it dims and lights up with the icons beside it.

If the background is a photo or a strong colour, use the app icon.

## Colours

| Name | Value | Use |
|---|---|---|
| Teal | `#0E8783` | The U on light backgrounds |
| Light teal | `#2CC4B5` | The U on dark backgrounds |
| Coral | `#FB6750` | The ball, and small accents |
| Cream | `#FBF3E5` | The app icon's background |

Use flat colours, with no gradients.

For text:

- On white or cream, use teal for large headings only. It is slightly too light for small text.
- On dark backgrounds, light teal and coral are both readable at any size.
- Do not use coral or light teal for text on white or cream.

These colours are for the logo and for material about Unifideck. Inside Steam, the interface keeps Steam's own colours.

## Size and space

- Keep empty space around the logo, at least half the ball's width on every side.
- Below 32 px, use the logo without the background. The U is larger that way.
- Do not go below 16 px.

## The name

Write **Unifideck**: one word, with only the first letter a capital. Not "UnifiDeck", "Unifi Deck" or "UD".

There is no special lettering for the name. Next to the logo, set it in a plain bold sans-serif font.

## Do not

- Stretch, tilt or outline the logo, or add shadows.
- Change the colours, or move the ball.
- Use the logo in white on a blue square. It would look like Ubiquiti's UniFi icon, and the names are already close.
- Combine it with the logos of Steam, Steam Deck or a game store. Unifideck is not made or endorsed by them.

## Changing the logo

The SVG files in `assets/logo/` are the originals. The shape is used in more than one place, so change all of these together:

1. The three files in `assets/logo/`.
2. `assets/icon.png`, exported from the app icon:

   ```bash
   rsvg-convert -w 256 -h 256 assets/logo/unifideck-icon.svg -o assets/icon.png
   ```

3. `src/components/shared/UnifideckIcon.tsx`. Its `viewBox` has a wider margin, which makes it the same size as Steam's own icons. Keep that margin.

The installer shortcut, `scripts/Install Unifideck.desktop`, cannot show the logo, because people download it before anything of ours is on their device. It uses a U that Linux desktops already have: `format-text-underline`.
