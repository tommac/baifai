# bfz

A lossless compressor and decompressor written entirely in BAIFAI. The codec is a program of the code library, [16_codecs/1008_lz_huffman_codec.bfc](https://github.com/tommac/baifai-library/blob/main/16_codecs/1008_lz_huffman_codec.bfc), used here without a change. [bfz.bfc](bfz.bfc) adds the command line.

## Build and run

```bash
make bfz
```

This needs a Mac with Apple silicon, `make rebuild` to have run once, and the library beside this repository in `../baifai-library` (or `LIBRARY=/path/to/16_codecs`). The guest compiler builds the source and BAIFAI's own backend writes the program. No C compiler, assembler or linker takes part.

```bash
target/bfz/bfz c notes.txt notes.bfz
target/bfz/bfz d notes.bfz notes.txt
```

Without an output name the result goes to standard output. When the decoder reports a damaged file, the command exits with status 1 and emits no decoded data. bfz uses a custom single-file format described at the head of the library source.

The command holds the whole file in memory. Keep **both the input and the encoded file below 256 MiB**. In the current native runtime, an ordinary file of exactly 268,435,456 bytes fills the buffer. The reader reaches its limit before checking for end of file. See `read`, `whole` and `slurp` in [the runtime](../toolchain/native_rt.bfc). Headers and block overhead can make an archive larger than the original. Allow space for the result and working memory. A source size below the limit alone cannot guarantee a round trip.

## Recorded comparison with gzip

These results describe the [recorded run](results.json) on the builds and machine below. Rerun after changing the runtime or the codec. Compare cold startup and sustained throughput separately.

40 system files drawn by chance (seed 20261224977, ten from each size class) after the program was frozen. None had been used for tuning. An Apple M4 Pro with macOS 26.7.3 and its own gzip 479, `-6`; whole processes, fewest cycles of 30 rounds. Means are geometric.

| Files | Size | Compress | Decompress |
|---|---|---|---|
| under 4 KB | 3.3% smaller | 1.23x faster | 1.27x faster |
| 4 KB to 64 KB | 3.0% smaller | 1.20x | 1.22x |
| 64 KB to 1 MB | 13.3% smaller | 1.33x | 1.35x |
| 1 MB to 8 MB | 12.6% smaller | 1.43x | 1.38x |
| all 40 | 8.2% smaller | 1.29x | 1.30x |

Against `gzip -9` the 40 files are 7.4% smaller. The codec has since been changed for the sake of its proofs; it still gives the same bytes for all 40.

Where gzip wins:

- **Size, 4 of 40.** An uncompressed sound is 1.0% larger than gzip's, an RTF text 0.6%, a neural network's weights 0.5%, and one file by 10 bytes.
- **Compression speed, 1 of 40.** `l4-smolberto.plist`, 20,000 small records, takes longer (0.79x) and comes out 10.5% smaller. Nearly every new byte there might begin a repeat, and the processor guesses wrong. Four more are within 5% of gzip.
- **Decompression speed, none of 40.** The closest is 1.13x.
- **Memory, always.** Compressing takes 4 MB for a file of 58 KB, 76 MB for 3.7 MB and 140 MB for 8 MB; decompressing the last takes 17 MB. gzip takes 1 to 2 MB.

Two samples before this one were held out too, until their losses were seen and worked on. The first had 5 files larger than gzip's and 6 slower to decompress, down to 0.88x. The second had 1 larger, by 0.4%, and 3 slower to compress, down to 0.93x, when its closest files ran 80 rounds. [results.json](results.json) has the losses of the first and every row of the second.

The computer was busy with other work, at a load of 36 to 120. That only ever adds cycles, so the fewest of many rounds are compared, but differences of a few percent can't be told apart: another race over the same 40 files put one of them at 0.97x that is at 1.18x here. There are no measurements on other processors or against other builds of gzip.

```bash
make bfz-race FILES="a.txt b.bin" ROUNDS=30
```

## Where the speed comes from

[native_lz.bfc](../toolchain/native_lz.bfc) has 19 kernels: the codec's loops once more, in BAIFAI's runtime language, working on memory. The backend puts one in where a function of the program has the same content hash as the library's. If one no longer matches, the build stops.

Without them the same program gives the same bytes, but slowly: about 3.7 times the cycles for compressing a file of 58 KB and 7.5 times for one of 3.7 MB; 1.6 and 12 times for decompressing. That is slower than gzip. [feedback.json](feedback.json) says what the language and its backend need so that the kernels can go.

A kernel stops the program when it gets arguments that `compress` and `decompress` never pass, such as a negative count. Whoever calls the codec's inner functions directly should build without `native_lz.bfc`.

## Checks

The codec is tested, not proven: the library's gate lists it as `tested`.

```bash
make bfz-check
```

This runs [check.bfc](check.bfc) with and without the kernels, and both must print the same:

- 80,000 made-up arguments for each of the 19 functions
- 4,000 damaged files: each is refused or gives the original, never anything else
- 1,600 made-up texts, there and back

24 faults were planted in the kernels, one at a time. The check catches all of them. Two got through at first: one gave memory back while it was in use, the other followed a link that had been overwritten. The check has cases for both now.

The check value finds damage by accident. It is no protection against somebody who changes a file on purpose.
