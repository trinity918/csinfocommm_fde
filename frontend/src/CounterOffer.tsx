import { FileSearch, Gavel, SlidersHorizontal, TriangleAlert } from 'lucide-react'
import { type Assessment, type CounterOffer, type CounterOption, HELP, money, plural } from './api'

export type Preset = { principal: number; months: number; label: string }

// FOIR passes on evidence with no open integrity items.
export const settled = (result: Assessment) =>
  ['POL-002', 'POL-008'].every((id) => result.rules.some((r) => r.id === id && r.status === 'pass'))

function Option({
  heading,
  option,
  load,
  use,
}: {
  heading: string
  option: CounterOption
  load?: (preset: Preset) => void
  use?: (preset: Preset) => void
}) {
  return (
    <div className="counter-option">
      <small>{heading}</small>
      <strong>
        {money(option.principal)} over {plural(option.months, 'month')}
      </strong>
      <span>
        EMI {money(option.emi)} · FOIR {option.foir.toFixed(2)}%
      </span>
      {load && (
        <button
          type="button"
          className="link"
          onClick={() => load({ principal: option.principal, months: option.months, label: heading })}
        >
          <SlidersHorizontal size={15} />
          Load into Simulate
        </button>
      )}
      {use && (
        <button
          type="button"
          className="link"
          onClick={() => use({ principal: option.principal, months: option.months, label: heading })}
        >
          <Gavel size={15} />
          Use these terms in the decision
        </button>
      )}
    </div>
  )
}

export default function CounterOfferCard({
  offer,
  passes,
  load,
  use,
  focus,
}: {
  offer?: CounterOffer
  // Hands the option's terms (at the requested rate) to the decision form.
  use?: (preset: Preset) => void
  // True only when POL-002 and POL-008 both pass. An unknown FOIR is not "within
  // the cap", and a FOIR read from evidence with open items is not yet settled.
  passes: boolean
  load?: (preset: Preset) => void
  focus?: (title: string, ids: string[]) => void
}) {
  if (!offer) return null
  if (!offer.needed)
    return passes && (
      <p className="counter-quiet">
        FOIR is within the {offer.cap_pct}% cap at these terms. No restructure needed.
      </p>
    )
  return (
    <section className="counter-offer" aria-labelledby="counter-title">
      <h3 id="counter-title" title={HELP.counter}>
        FOIR counter-offer
      </h3>
      <p className="tiny">
        The requested terms exceed the {offer.cap_pct}% FOIR cap (POL-002). These terms would meet it. They
        address FOIR only, and whether to offer them is the officer's decision.
      </p>
      {!offer.available ? (
        <p className="counter-none">{offer.reason ?? 'No terms within policy meet the FOIR cap.'}</p>
      ) : (
        <div className="counter-options">
          {offer.max_principal && (
            <Option heading="Largest principal at the requested tenure" option={offer.max_principal} load={load} use={use} />
          )}
          {offer.min_months && (
            <Option heading="Shortest tenure for the requested principal" option={offer.min_months} load={load} use={use} />
          )}
        </div>
      )}
      {!!offer.other_blockers.length && (
        <p className="counter-blockers" role="note">
          <TriangleAlert size={15} />
          Restructuring alone will not make this case approvable. {offer.other_blockers.join(', ')}{' '}
          {offer.other_blockers.length === 1 ? 'also fails' : 'also fail'} and must be resolved separately.
        </p>
      )}
      <p className="tiny">{offer.formula}</p>
      {focus && !!offer.sources.length && (
        <button type="button" className="link" onClick={() => focus('FOIR counter-offer', offer.sources)}>
          <FileSearch size={15} />
          View evidence ({offer.sources.length})
        </button>
      )}
    </section>
  )
}
