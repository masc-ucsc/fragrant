-- Round-robin admission in Garden's nine-port Jasmine switch.
namespace Jasmine

abbrev Port := Fin 9

def advance (cursor : Port) (distance : Nat) : Port :=
  ⟨(cursor.val + distance) % 9, Nat.mod_lt _ (by decide)⟩

def grant (cursor : Port) (accept : Bool) (eligible : Port → Bool) : Option Port :=
  if accept then ((List.range 9).map (advance cursor)).find? eligible else none

def nextCursor (cursor : Port) (winner : Option Port) : Port :=
  match winner with
  | some port => advance port 1
  | none => cursor

theorem stalled (cursor : Port) (eligible : Port → Bool) :
    nextCursor cursor (grant cursor false eligible) = cursor := by
  rfl

theorem onlyEligible (cursor i : Port) (accept : Bool) (eligible : Port → Bool)
    (h : grant cursor accept eligible = some i) : eligible i = true := by
  cases accept
  · contradiction
  · exact List.find?_some h

theorem workConserving (cursor i : Port) (eligible : Port → Bool)
    (h : eligible i = true) : grant cursor true eligible ≠ none := by
  intro empty
  simp only [grant, ite_true, List.find?_eq_none] at empty
  have member : i ∈ (List.range 9).map (advance cursor) := by
    apply List.mem_map.mpr
    refine ⟨(i.val + 9 - cursor.val) % 9, List.mem_range.mpr (Nat.mod_lt _ (by decide)), ?_⟩
    apply Fin.ext
    simp only [advance]
    omega
  exact (empty i member) h

-- At full contention each admission moves priority to the next port.
theorem fullContention (cursor : Port) :
    grant cursor true (fun _ => true) = some cursor := by
  change some (advance cursor 0) = some cursor
  simp [advance, Nat.mod_eq_of_lt cursor.isLt]

theorem fullRound (cursor : Port) :
    (List.range 9).foldl (fun c _ => nextCursor c (grant c true (fun _ => true))) cursor = cursor := by
  revert cursor
  decide

end Jasmine
