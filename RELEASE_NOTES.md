# Pilot verification

The unlisted pilot ran on December 5, 2026, using runtime commit `c687863f74e0ec1365aebd068326105c35d1e0ba`. YouTube Live Control Room marked the event complete and still listed its visibility as **Unlisted**. The archive is shared separately with the channel owner.

## Real player

- The viewer showed horizontal 1280 × 720 video at 30 fps. Player statistics identified an AAC audio track. The player was unmuted and running.
- Squirtle fought and gained experience. The agent collected the parcel in Viridian City, returned to Pallet Town, and stopped in Professor Oak’s lab. The final recorded checkpoint was map `40`, tile `(5, 3)`, with zero badges.
- The game screen retained its English text, with a Portuguese-only translation band below it. The goal, decision, and team indicators displayed both languages.
- Two encoder attempts restarted before the event went on air. The third attempt supplied the live preview and video. The campaign process stopped at 08:20:31 Brasília time after writing its checkpoint.

## Controlled rehearsal

- The Linux container passed 36 automated tests for the pilot commit. A seven-minute isolated capture verified H.264 video and stereo AAC at three audio sampling points. A separate local receiver test interrupted the connection and recorded video and audio on both sides of the interruption.
- The campaign resumed at the same playable location from its checkpoint. The signed 32-bit sample-count boundary passed an accelerated arithmetic test. Continuous audio across a full 13-hour session remains unverified.
- The release uses its own code for input selection, emulator integration, the bilingual panel, and transmission. The cartridge image, state files, translation model assets, and stream credentials remain external.
