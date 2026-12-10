export class Ledger {
  private readonly entries: string[] = [];

  static empty(): Ledger {
    return new Ledger();
  }

  add(entry: string): number {
    this.entries.push(entry);
    return this.entries.length;
  }
}
