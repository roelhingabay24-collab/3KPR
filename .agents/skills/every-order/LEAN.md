# Lean: a calculation, for every input

Lean checks a proof that a rule holds for **all** inputs, not a sample. It fits small pure calculations. It is a large install (about 700 MB to download), so run `lean --version` first; if it is missing, ask before installing, or test the rule over a wide range of inputs and say it was tested, not proven.

1. State the rule in one sentence: "the shares always add up to the bill, and differ by at most one cent".
2. Copy the calculation into Lean as it is written in the code, in whole cents (`Nat` or `Int`). Nat subtraction stops at 0 and division rounds down: check that the code does the same, including for negative numbers.
3. State the rule as a theorem and prove it. `omega` settles most whole-number arithmetic; `induction` handles lists and repeats. If a proof will not go through, look for an input that breaks the rule before trying harder.
4. End the file with `#print axioms <theorem>`. `sorryAx` in the output means it is not proven. Run `lean file.lean`; done when it exits 0 without `sorryAx`.
5. **Compare with the real code**, or the proof is about a copy: print the Lean function's results for a grid of inputs with `#eval`, run the real function on the same grid, and compare every line. Include 0, 1, uneven splits and large values.

Starting point (accepted by Lean 4.37.1, no `sorryAx`; with `<` changed to `<=` in `share`, Lean rejects it):

```lean
def share (total people i : Nat) : Nat :=
  total / people + if i < total % people then 1 else 0

def sumTo (f : Nat → Nat) : Nat → Nat
  | 0 => 0
  | n + 1 => sumTo f n + f n

theorem sum_shares (q r n : Nat) :
    sumTo (fun i => q + if i < r then 1 else 0) n = q * n + min n r := by
  induction n with
  | zero => simp [sumTo]
  | succ n ih =>
    simp only [sumTo, ih, Nat.mul_succ]
    split <;> omega

theorem adds_up (total people : Nat) (h : 0 < people) :
    sumTo (share total people) people = total := by
  have h1 := sum_shares (total / people) (total % people) people
  have h2 := Nat.mod_lt total h
  have h3 := Nat.div_add_mod total people
  have h4 : people * (total / people) = total / people * people := Nat.mul_comm _ _
  unfold share
  omega

#print axioms adds_up
```

Report the theorem in plain words, that Lean accepted it, and separately that the copy matched the real code on N inputs. The match is tested; only the theorem is proven.
