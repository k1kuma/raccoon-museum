import { useEffect, useMemo, useState } from 'react';

type Manager = { id: string; name: string; color: string };
type Game = {
  a?: string | null; b?: string | null; aSeed?: number | null; bSeed?: number | null;
  aPoints?: number | null; bPoints?: number | null; label?: string | null;
};
type Round = { name: string; week: number; games: Game[]; byes?: { manager: string; seed: number }[] };
interface Props { season: number; rounds: Round[]; managers: Manager[]; opensOn: string; closesOn: string }

const titleGames = (round: Round) => round.games.filter((game) =>
  ['Quarterfinal', 'Semifinal', 'Championship'].includes(game.label || ''));
const keyFor = (round: number, game: number) => `r${round}-g${game}`;

function easternDay() {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date());
  const part = (type: string) => parts.find((item) => item.type === type)?.value || '';
  return `${part('year')}-${part('month')}-${part('day')}`;
}

function officialWinner(game: Game) {
  if (game.aPoints == null || game.bPoints == null || game.aPoints === game.bPoints) return null;
  return game.aPoints > game.bPoints ? game.a : game.b;
}

export default function BracketPredictor({ season, rounds, managers, opensOn, closesOn }: Props) {
  const active = easternDay() >= opensOn && easternDay() < closesOn;
  const storageKey = `ffm-bracket-${season}`;
  const [picks, setPicks] = useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem(storageKey) || '{}'); } catch { return {}; }
  });
  const names = useMemo(() => new Map(managers.map((manager) => [manager.id, manager.name])), [managers]);
  const colors = useMemo(() => new Map(managers.map((manager) => [manager.id, manager.color])), [managers]);
  const playoffRounds = useMemo(() => rounds.map((round) => ({ ...round, games: titleGames(round) })), [rounds]);
  const seeds = useMemo(() => {
    const out = new Map<string, number>();
    rounds.forEach((round) => {
      round.byes?.forEach((team) => out.set(team.manager, team.seed));
      round.games.forEach((game) => {
        if (game.a && game.aSeed) out.set(game.a, game.aSeed);
        if (game.b && game.bSeed) out.set(game.b, game.bSeed);
      });
    });
    return out;
  }, [rounds]);

  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(picks)); } catch {}
  }, [picks, storageKey]);

  if (!active || playoffRounds.length < 2) return null;

  const winnerFor = (roundIndex: number, gameIndex: number, entrants: (string | null)[], game: Game) => {
    const official = officialWinner(game);
    if (official) return official;
    const pick = picks[keyFor(roundIndex, gameIndex)];
    return entrants.includes(pick) ? pick : null;
  };
  const entrantsFor = (roundIndex: number, gameIndex: number, game: Game): (string | null)[] => {
    if (game.a && game.b) return [game.a, game.b];
    const previous = playoffRounds[roundIndex - 1]?.games || [];
    if (!previous.length) return [game.a || null, game.b || null];
    const winners = previous.map((prior, index) =>
      winnerFor(roundIndex - 1, index, entrantsFor(roundIndex - 1, index, prior), prior));
    const byes = roundIndex === 1 ? (playoffRounds[0].byes || []).map((team) => team.manager) : [];
    if (winners.some((manager) => !manager)) {
      // The bye teams are known before either quarterfinal has a winner. Keep
      // them on screen after a reset; only their reseeded opponents are TBD.
      const orderedByes = [...byes].sort((a, b) => (seeds.get(a) || Infinity) - (seeds.get(b) || Infinity));
      return roundIndex === 1 ? [game.a || orderedByes[gameIndex] || null, null] : [null, null];
    }
    const remaining = [...byes, ...winners].filter((manager): manager is string => Boolean(manager))
      .sort((a, b) => (seeds.get(a) || Infinity) - (seeds.get(b) || Infinity));
    // Yahoo reseeds every round: the best remaining seed meets the worst remaining seed.
    return [remaining[gameIndex] || null, remaining[remaining.length - 1 - gameIndex] || null];
  };

  return (
    <div className="bracket-predictor">
      <div className="predictor-intro">
        <p>Pick each winner to build your title path. Your bracket stays only in this browser.</p>
        <button className="predictor-reset" type="button" onClick={() => setPicks({})}>Clear picks</button>
      </div>
      <div className="predictor-rounds">
        {playoffRounds.map((round, roundIndex) => (
          <section className="predictor-round" key={round.week}>
            <h3>{round.name} <span>Week {round.week}</span></h3>
            {round.games.map((game, gameIndex) => {
              const entrants = entrantsFor(roundIndex, gameIndex, game);
              const winner = winnerFor(roundIndex, gameIndex, entrants, game);
              const official = Boolean(officialWinner(game));
              return (
                <div className="predictor-game" key={keyFor(roundIndex, gameIndex)}>
                  {entrants.map((manager, side) => manager ? (
                    <button key={manager} type="button"
                      className={winner === manager ? 'is-picked' : undefined}
                      aria-pressed={winner === manager}
                      disabled={official}
                      onClick={() => setPicks((current) => ({ ...current, [keyFor(roundIndex, gameIndex)]: manager }))}>
                      <i style={{ background: colors.get(manager) }} />
                      <span>{names.get(manager) || manager}</span>
                      {seeds.get(manager) && <em>#{seeds.get(manager)}</em>}
                    </button>
                  ) : <span className="predictor-tbd" key={`tbd-${side}`}>Pick earlier round</span>)}
                  {official && <small>Official result</small>}
                </div>
              );
            })}
          </section>
        ))}
      </div>
    </div>
  );
}
