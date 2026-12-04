# How ratings make suggestions better (and not narrower)

The risk with any rating loop is that it rebuilds the Spotify bubble: rate a few things low, and
the system stops showing you that whole area. This loop is built to learn without closing doors.

## What a rating captures
1. **Score 1-5**, anchored so scores mean the same thing over time:
   1 = actively disliked, 2 = not for me, 3 = fine, wouldn't seek it out,
   4 = like it, adding to my library, 5 = love it / will replay.
2. **Already know it** (`--known`): not a score. It means the pick missed on novelty. It never counts
   against taste. It does count toward the known-rate, which flags a stale library import.
   The slot is refilled immediately and the song is added to the library so it never returns.
3. **Want more** (`--more yes`): "not my thing, but I'd explore this artist/scene further." A 3 with
   Want-more counts as a win for a reach pick. Enjoyment and curiosity are different signals, and
   curiosity is what widens taste.
4. **Replayed** (`--replay`): the strongest signal there is. Behavior beats a number given in the moment.
   Ask about it a week later ("did you go back to anything from last week?").
5. **A few words on why**: the most valuable field. "Loved the bass, hated the vocals" lets the
   skill adjust one feature instead of punishing a whole genre. Ask for it, never require it.

## The model (see `calibrate` in scripts/ledger.py)
- **Per-tier win rate** vs target: fit 70%, bridge 50%, reach 30%. A win is 4+ (or 3 with Want-more).
  A reach tier at 0% wins means the reaches are too far; at 60% they are not reaching. Each tier has a
  **distance dial** (1-10) recomputed from those win rates and used when choosing the next picks.
  Healthy reach ratings are *lower* than fit ratings. If everything scores 4-5, make reaches bolder.
- **Feature weights with shrinkage**: each genre, feature tag, country, region, era and language gets a
  weight = shrunken average rating. A tag with one rating barely moves; it takes several ratings across
  *different artists* to trust it. Ratings get a small tier offset (+0.25 bridge, +0.5 reach) so
  reaches are not penalised for being hard.
- **Only musical features steer** (genre and feature tags such as "jangly guitar"). Country, region, language
  and era weights are reported for information but never used to steer, because a low score on one Brazilian
  song says nothing about Brazil.
- **Weights steer fit and bridge only.** Reach slots deliberately ignore expected taste. Two of the
  three reach picks each week come from the least-covered regions/genres in the last 28 days.
- **No permanent blacklists.** A genre goes on the *soft lean-out* list only after 3+ low ratings across
  2+ artists. Even then it is retried every ~8 weeks, with a different entry point (another era, another
  country's take, a more accessible gateway track), because the first song may have been the wrong door.
- **Reach doors that opened** (reach picks that won) are recorded. Neighbors of those become future
  bridge picks. This is how a reach turns into permanent taste.

## Habits that keep ratings honest
- Rate after a real listen (the whole song, ideally twice for albums), not on first impression.
- Rate the music, not the distance: "interesting but not for me" is a 3 plus Want-more, not a 1.
- Monthly anchor: name the best and worst pick of the month. Re-read them next month to catch rating drift.
- Run `calibrate` after every batch of ratings. It is cheap and idempotent.

## Failure modes to watch
| Symptom | Cause | Fix |
|---|---|---|
| Everything is 4-5, reach win rate > 50% | Reaches too safe | Raise the reach dial; pick less-accessible gateway tracks |
| Reach win rate near 0 over 8+ picks | Reaches too far, or no entry point given | Lower dial; add a stronger "listen for" note; choose the most approachable song of a tradition |
| Known-rate > 25% | Library export is stale or incomplete | Re-import; also import streaming history, not only likes |
| One region/genre dominates | Weights over-steering | Check coverage; reach slots must come from deficits |
| Ratings cluster at 3 | Scale anxiety | Use Want-more and Replayed; they carry the signal |
