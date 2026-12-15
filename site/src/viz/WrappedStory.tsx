import { useEffect, useMemo, useState } from 'react';

type Week = { week: number; pts: number; med: number; avg: number; res: string; opp: string };
type Season = {
  team: string; wins: number; losses: number; ties?: number; pointsFor: number; rank: number; seed?: number;
  vsMedian?: string; allPlay?: { luck?: number }; trend?: { weeks: Week[]; aboveMedian: number };
  carry?: { topName?: string; top1?: number; top3?: number; players?: { name: string; pos: string; pts: number; starts: number }[] };
  draft?: { grade?: string; rank?: number; best?: { player: string; pos: string; round: number; voe: number } };
};

interface Props {
  manager: { id: string; name: string; color: string; initials: string };
  season: Season;
  seasonYear: number;
  lastWeek: number;
  teamCount: number;
}

const fmt = (value: number) => value.toLocaleString('en-US', { maximumFractionDigits: 1 });
const ordinal = (value: number) => {
  const endings = ['th', 'st', 'nd', 'rd'];
  const mod = value % 100;
  return `${value}${endings[(mod - 20) % 10] || endings[mod] || endings[0]}`;
};

export default function WrappedStory({ manager, season, seasonYear, lastWeek, teamCount }: Props) {
  const [slide, setSlide] = useState(0);
  const [progress, setProgress] = useState(0);
  const weeks = season.trend?.weeks || [];
  const bestWeek = useMemo(() => weeks.reduce<Week | null>((best, week) => !best || week.pts > best.pts ? week : best, null), [weeks]);
  const streak = useMemo(() => {
    let best = 0, current = 0, label = '';
    weeks.forEach((week) => {
      if (week.res === 'W') { current += 1; if (current > best) { best = current; label = 'win'; } }
      else if (week.res === 'L') { current += 1; if (current > best) { best = current; label = 'loss'; } }
      else current = 0;
    });
    return best > 1 ? `${best}-game ${label} streak` : null;
  }, [weeks]);
  const topPlayer = season.carry?.players?.[0];
  const record = `${season.wins}-${season.losses}${season.ties ? `-${season.ties}` : ''}`;
  const rankCopy = season.rank === 1 ? 'league leader' : `${ordinal(season.rank)} place`;
  const luck = season.allPlay?.luck;
  const slides = [
    {
      kicker: `${seasonYear} SEASON WRAPPED`,
      title: `${manager.name}, this was your season.`,
      detail: `${season.team} · through Week ${lastWeek}`,
      stat: record,
      caption: `${rankCopy} in a ${teamCount}-team league.`,
      art: '✦',
    },
    {
      kicker: 'THE RECEIPTS',
      title: 'Points on the board.',
      detail: 'Regular-season points scored',
      stat: fmt(season.pointsFor),
      caption: `${season.vsMedian || '—'} against the weekly median.${streak ? ` Your peak run: a ${streak}.` : ''}`,
      art: '↗',
    },
    {
      kicker: 'PEAK PERFORMANCE',
      title: bestWeek ? `Week ${bestWeek.week} was the high point.` : 'Your biggest week is still loading.',
      detail: bestWeek ? `Against ${bestWeek.opp}` : 'Weekly score data',
      stat: bestWeek ? fmt(bestWeek.pts) : '—',
      caption: bestWeek ? `${(bestWeek.pts - bestWeek.med) >= 0 ? '+' : ''}${fmt(bestWeek.pts - bestWeek.med)} versus the league median.` : '',
      art: '⚡',
    },
    {
      kicker: 'YOUR RIDE OR DIE',
      title: topPlayer ? `${topPlayer.name} carried weight.` : 'Your lineup did the work.',
      detail: topPlayer ? `${topPlayer.pos} · started ${topPlayer.starts} times` : 'Starting lineup',
      stat: season.carry?.top1 ? `${Math.round(season.carry.top1 * 100)}%` : '—',
      caption: topPlayer ? `${fmt(topPlayer.pts)} starting points. Your top three supplied ${Math.round((season.carry?.top3 || 0) * 100)}% of the total.` : '',
      art: '♟',
    },
    {
      kicker: 'DRAFT RECEIPT',
      title: season.draft?.grade ? `Your draft earned a ${season.draft.grade}.` : 'Draft grade pending.',
      detail: season.draft?.rank ? `${ordinal(season.draft.rank)} in the league` : 'Draft value',
      stat: season.draft?.best ? season.draft.best.player : '—',
      caption: season.draft?.best ? `${season.draft.best.pos}, Round ${season.draft.best.round}: ${season.draft.best.voe >= 0 ? '+' : ''}${fmt(season.draft.best.voe)} value over expected.` : '',
      art: '⌁',
    },
    {
      kicker: 'THE PLAYOFFS AWAIT',
      title: `The story isn’t over.`,
      detail: `${seasonYear} Season Wrapped`,
      stat: `#${season.seed || season.rank}`,
      caption: luck == null ? 'Keep writing the next chapter.' : `${luck >= 0 ? '+' : ''}${fmt(luck)} schedule luck so far. Share the receipts, then get back to work.`,
      art: '🏆',
    },
  ];
  const current = slides[slide];
  const close = () => { window.location.href = '../'; };

  useEffect(() => {
    const duration = 4000;
    const started = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      setProgress(Math.min(1, (now - started) / duration));
      if (now - started < duration) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    const timer = window.setTimeout(() => {
      setSlide((currentSlide) => (currentSlide + 1) % slides.length);
      setProgress(0);
    }, duration);
    return () => { cancelAnimationFrame(frame); window.clearTimeout(timer); };
  }, [slide, slides.length]);

  useEffect(() => {
    const onKeydown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        setSlide((currentSlide) => Math.max(0, currentSlide - 1));
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        setSlide((currentSlide) => (currentSlide + 1) % slides.length);
      } else if (event.key === 'Escape') {
        event.preventDefault();
        close();
      }
    };
    window.addEventListener('keydown', onKeydown);
    return () => window.removeEventListener('keydown', onKeydown);
  }, [slides.length]);

  const previousSlide = () => setSlide((currentSlide) => Math.max(0, currentSlide - 1));
  const nextSlide = () => setSlide((currentSlide) => (currentSlide + 1) % slides.length);
  const share = async () => {
    const shareData = { title: `${manager.name}'s ${seasonYear} Wrapped`, text: `${manager.name}: ${record}, ${fmt(season.pointsFor)} points through Week ${lastWeek}.`, url: location.href };
    try {
      if (navigator.share) await navigator.share(shareData);
      else { await navigator.clipboard.writeText(location.href); window.alert('Wrapped link copied.'); }
    } catch { /* cancelled */ }
  };

  return <section className="wrapped-modal" style={{ '--wrapped': manager.color } as React.CSSProperties} role="dialog" aria-modal="true" aria-label={`${manager.name}'s ${seasonYear} season wrapped`}
    onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
    <div className="wrapped">
      <div className="wrapped-progress" aria-hidden="true">{slides.map((_, index) => <i key={index}
        className={index < slide ? 'is-done' : index === slide ? 'is-active' : ''}
        style={index === slide ? ({ '--story-progress': `${progress * 100}%` } as React.CSSProperties) : undefined} />)}</div>
      <div className="wrapped-card">
      <button className="wrapped-tap wrapped-prev" type="button" aria-label="Previous story" onClick={previousSlide} />
      <button className="wrapped-tap wrapped-next" type="button" aria-label={slide === slides.length - 1 ? 'Restart story' : 'Next story'} onClick={nextSlide} />
      <div className="wrapped-top">
        <span className="wrapped-avatar">{manager.initials}</span><span>{manager.name}'s Wrapped</span>
      </div>
      <div className="wrapped-content" key={slide}>
        <span className="wrapped-art" aria-hidden="true">{current.art}</span>
        <p className="wrapped-kicker">{current.kicker}</p>
        <h1>{current.title}</h1>
        <p className="wrapped-detail">{current.detail}</p>
        <strong className="wrapped-stat">{current.stat}</strong>
        <p className="wrapped-caption">{current.caption}</p>
      </div>
      {slide === slides.length - 1 && <button type="button" className="wrapped-share" onClick={share}>Share your Wrapped</button>}
      </div>
    </div>
  </section>;
}
