import type { RegisterType } from './api';

/** A value from the address list of a meter. */
export interface ListedRegister {
  register: number;
  path: string;
  type: RegisterType;
}

/** The names Janitza uses in the address list of the UMG 800, without those that are no numbers. */
const TYPES: Record<string, RegisterType> = {
  uint16: 'uint16',
  uint32: 'uint32',
  uint64: 'uint64',
  short: 'int16',
  int16: 'int16',
  integer: 'int32',
  int32: 'int32',
  long: 'int64',
  int64: 'int64',
  float: 'float32',
  double: 'float64',
};
const REGISTERS: Record<RegisterType, number> = {
  int16: 1,
  uint16: 1,
  int32: 2,
  uint32: 2,
  float32: 2,
  int64: 4,
  uint64: 4,
  float64: 4,
};
const LONGEST_ROW = 100;

/**
 * Reads lines of "address,browsePath,length,type,scale,readOnly,comment".
 * One line can stand for several values that follow each other.
 */
export function readAddressList(text: string): ListedRegister[] {
  const found: ListedRegister[] = [];
  for (const line of text.split(/\r?\n/)) {
    const [address, path, length, kind] = line.split(/[,;]/).map((part) => part.trim());
    const type = TYPES[kind?.toLowerCase() ?? ''];
    const start = Number(address);
    if (!type || !path || !address || !Number.isInteger(start)) continue;
    const count = Math.min(Math.max(Number(length) || 1, 1), LONGEST_ROW);
    for (let index = 0; index < count; index++) {
      const register = start + index * REGISTERS[type];
      if (register < 0 || register + REGISTERS[type] > 65536) break;
      found.push({ register, path: count > 1 ? `${path} (${index + 1})` : path, type });
    }
  }
  return found;
}

/** Entries that contain every word, for example "power L1". */
export function searchList(list: ListedRegister[], search: string): ListedRegister[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  return list.filter((entry) => {
    const text = `${entry.register} ${entry.path}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}
