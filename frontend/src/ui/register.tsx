import { useMemo } from "react";
import { isFree, registerNames, ticked, watchNames } from "@/lib/buy";
import { Button } from "./controls";
import type { Col } from "./table";

type Ticks = { sel: Set<string>; clear: () => void };
/** In a row: there as soon as its name is free, whatever list it stands on. */
export const RegisterButton = ({ r, account, className }: { r: any; account: string; className?: string }) =>
  isFree(r) ? <Button size="sm" variant="primary" className={className} onClick={() => registerNames([r], account)}>Register</Button> : null;
/** Its column. A list without a free name doesn't have it, so the others keep their room. */
export const registerCol = (rows: any[], account: string): Col[] => (rows.some(isFree) ? [{ id: "act", head: "", w: "100px", right: true, cell: (r) => <RegisterButton r={r} account={account} /> }] : []);
/** For the ticked names, in the bar of every list with free ones. Always there: where none is free, it says so. */
export function RegisterTicked({ sel, rows, account, plain }: { sel: Ticks; rows: any[]; account: string; plain?: boolean }) {
  const list = useMemo(() => ticked(sel.sel, rows), [sel.sel, rows]);
  return <Button size="sm" variant={plain || !list.some(isFree) ? "plain" : "primary"} onClick={() => registerNames(list, account, sel.clear)}>Register</Button>;
}
/** Register and Watch: the one that fits the ticked names stands out. `then`: once they are watched. */
export function BuyActions({ sel, rows, account, then }: { sel: Ticks; rows: any[]; account: string; then?: () => unknown }) {
  const free = useMemo(() => ticked(sel.sel, rows).some(isFree), [sel.sel, rows]);
  return <><RegisterTicked sel={sel} rows={rows} account={account} />
    <Button size="sm" variant={free ? "plain" : "primary"} onClick={async () => { await watchNames([...sel.sel], account); sel.clear(); await then?.(); }}>Watch</Button></>;
}
