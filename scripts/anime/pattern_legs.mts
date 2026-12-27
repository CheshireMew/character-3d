// Anime Pilot models/legs.ts (c) 2026 Andrew DiZenzo, MIT. See ../../LICENSE-anime-pilot.txt.
import {buildBelt} from "./pattern_belt.mts";
import {buildBoots} from "./pattern_boots.mts";

import {buildHolster} from "./pattern_holster.mts";
import {buildPads} from "./pattern_pads.mts";

import {Sculpt} from "./pattern_bodymath.mts";
import {buildTrousers, trousersOf} from "./pattern_trousers.mts";

/** Everything she wears from the waist down, but for the coat. */
export async function buildLegs(rig: Rig, fig: Figure, to: Sculpt): Promise<void> {
    const cloth = trousersOf(rig, fig);
    await buildTrousers(rig, fig, cloth, to);
    await buildBelt(rig, cloth, to);
    await buildHolster(rig, cloth, to);
    await buildPads(cloth, to);
    await buildBoots(rig, to);
}
