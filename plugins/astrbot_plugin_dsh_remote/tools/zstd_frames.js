// Decompress a DSH session log: the file is a sequence of concatenated zstd
// frames (one per append), and zlib.zstdDecompressSync only reads the first.
const fs = require("fs");
const z = require("zlib");

const file = process.argv[2];
const buf = fs.readFileSync(file);
const magic = [0x28, 0xb5, 0x2f, 0xfd];
const starts = [];
for (let i = 0; i < buf.length - 3; i += 1) {
  if (buf[i] === magic[0] && buf[i + 1] === magic[1] && buf[i + 2] === magic[2] && buf[i + 3] === magic[3]) {
    starts.push(i);
  }
}
const chunks = [];
starts.forEach((start, index) => {
  const end = index + 1 < starts.length ? starts[index + 1] : buf.length;
  try {
    chunks.push(z.zstdDecompressSync(buf.subarray(start, end)));
  } catch (err) {
    // Skip a corrupt frame instead of failing the whole session.
  }
});
process.stdout.write(Buffer.concat(chunks));
