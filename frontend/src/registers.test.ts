import { expect, test } from 'vitest';
import { readAddressList, searchList } from './registers';

const LIST = `version,1,fileVersion,1
address,browsePath,length,type,scale,readOnly,comment
#leere Zeile
,,,
50,Device/Info/SerialNumber,1,UInt64,,1,Kommentar, auch mit Komma
60,Device/Info/Name,32,String,,1,
19000,Measured/Voltage/L-N[],3,Float,,1,\r
70000,Zu/weit,1,Float,,1,
`;

test('reads the numbers from the address list of a meter', () => {
  expect(readAddressList(LIST)).toEqual([
    { register: 50, path: 'Device/Info/SerialNumber', type: 'uint64' },
    { register: 19000, path: 'Measured/Voltage/L-N[] (1)', type: 'float32' },
    { register: 19002, path: 'Measured/Voltage/L-N[] (2)', type: 'float32' },
    { register: 19004, path: 'Measured/Voltage/L-N[] (3)', type: 'float32' },
  ]);
  expect(readAddressList('irgendein Text')).toEqual([]);
});

test('finds entries by words and by register', () => {
  const list = readAddressList(LIST);
  expect(searchList(list, 'voltage (2)').map((entry) => entry.register)).toEqual([19002]);
  expect(searchList(list, '19004')).toHaveLength(1);
  expect(searchList(list, '')).toHaveLength(4);
});
