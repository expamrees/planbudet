import Link from "next/link";
import "./gaming-entry.css";

export const gamingGuidePath = "/afisha/gta-6-spb";

export function GamepadIcon({ className }: { className?: string }) {
  return <svg className={className} viewBox="0 0 32 24" fill="none" aria-hidden="true">
    <path d="M9 4h14c3 0 4.5 2.5 5.5 6l1.2 5.6c.8 3.7-3.1 5.4-5.2 3L21 15H11l-3.5 3.6c-2.1 2.4-6 .7-5.2-3L3.5 10C4.5 6.5 6 4 9 4Z" stroke="currentColor" strokeWidth="1.7"/>
    <path d="M10 7v6M7 10h6" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/>
    <circle cx="23" cy="8" r="1.2" fill="currentColor"/><circle cx="26" cy="11" r="1.2" fill="currentColor"/>
  </svg>;
}

export function GamingNavLink({ onNavigate }: { onNavigate?: () => void }) {
  return <Link className="g-gaming-nav" href={gamingGuidePath} prefetch={false} onClick={onNavigate}>
    <GamepadIcon />Где поиграть<span className="g-gaming-new">GTA VI</span>
  </Link>;
}

export function GamingHomeEntry() {
  return <Link className="g-gaming-promo" href={gamingGuidePath} prefetch={false} aria-label="Где поиграть в GTA VI в Петербурге — открыть подборку, 18+">
    <span className="g-gaming-promo-icon"><GamepadIcon /></span>
    <span className="g-gaming-promo-copy"><span className="g-gaming-promo-label">НОВЫЙ ПЛАН НА ВЕЧЕР · 18+</span><strong>GTA VI уже в городе</strong><span>Где поиграть в Петербурге: адреса, цены и игровые вечеринки</span></span>
    <span className="g-gaming-promo-cta">Выбрать место</span>
  </Link>;
}
