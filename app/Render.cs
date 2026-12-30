// Windows .NET Framework renderer. stdout is a BGRA video stream, stderr reports progress.
using System;
using System.IO;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.Threading.Tasks;

internal static unsafe class Render {
    const int W = 1920, H = 1080, N = W * H;
    static readonly uint[] current = new uint[N], previous = new uint[N];
    static readonly ParallelOptions workers = new ParallelOptions { MaxDegreeOfParallelism = 6 };

    static double Ease(double value) {
        value = Math.Max(0, Math.Min(1, value));
        return value * value * (3 - 2 * value);
    }

    // Color channels only. Alpha is applied in the annotation pass.
    static uint Mix(uint a, uint b, uint amount) {
        uint rb = (((a & 0xff00ff) * (256 - amount) + (b & 0xff00ff) * amount) >> 8) & 0xff00ff;
        return rb | ((((a & 0xff00) * (256 - amount) + (b & 0xff00) * amount) >> 8) & 0xff00);
    }

    static uint[] Load(string path, bool isBase, out int w, out int h) {
        using (Bitmap bitmap = new Bitmap(path)) {
            w = bitmap.Width;
            h = bitmap.Height;
            if ((isBase && (w != W || h != H)) || w > W || h > H)
                throw new InvalidDataException("Invalid dimensions: " + path);
            uint[] pixels = new uint[w * h];
            var data = bitmap.LockBits(new Rectangle(0, 0, w, h),
                ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            try {
                fixed (uint* dest = pixels) {
                    for (int y = 0; y < h; y++) {
                        byte* row = (byte*)data.Scan0 + y * data.Stride;
                        Buffer.MemoryCopy(row, dest + y * w, w * 4, w * 4);
                    }
                }
            } finally { bitmap.UnlockBits(data); }
            return pixels;
        }
    }

    sealed class Page {
        public readonly int index, duration, fadeIn, fadeOut;
        public readonly bool editorial;
        readonly bool film;
        readonly int left, top, width, height;
        readonly uint[] background, annotation;
        readonly int[] lineByRow;
        readonly int lineCount;

        public Page(int id, string line) {
            string[] fields = line.Split('\t');
            index = id;
            duration = int.Parse(fields[0]);
            fadeIn = int.Parse(fields[1]);
            fadeOut = int.Parse(fields[2]);
            left = int.Parse(fields[3]);
            top = int.Parse(fields[4]);
            string theme = fields.Length > 7 ? fields[7] : "journal";
            film = theme == "film";
            editorial = theme == "editorial";
            int w, h;
            background = Load(fields[5], true, out w, out h);
            annotation = fields[6].Length == 0
                ? new uint[0] : Load(fields[6], false, out width, out height);
            if (left < 0 || top < 0 || left > W - width || top > H - height)
                throw new InvalidDataException("Invalid annotation position at page " + (id + 1));
            if (editorial && height > 0) {
                // Transparent gutters separate printed lines. Keep each line rigid
                // while it rises, even if the overlay also contains small ornaments.
                lineByRow = new int[height];
                int last = -1;
                for (int y = 0; y < height; y++) {
                    for (int x = 0; x < width; x++) {
                        if ((annotation[y * width + x] >> 24) < 16) continue;
                        if (last < 0 || y - last > 5) lineCount++;
                        last = y;
                        break;
                    }
                    lineByRow[y] = Math.Max(0, lineCount - 1);
                }
            }
        }

        void DrawPrint(int t, uint[] dst) {
            // Printed pages hold still after the initial slide, preserving fine type.
            Array.Copy(background, dst, N);
            if (lineCount == 0) return;
            double available = Math.Max(1, duration - .5 * (fadeIn + fadeOut));
            double rise = Math.Min(9, available * .33);
            double stagger = Math.Min(Math.Min(8, (lineCount - 1) * 3), available * .2);
            double elapsed = t + 1 - fadeIn * .5;
            int baseRow = top;
            uint fade = 0;
            fixed (uint* target = dst, note = annotation) {
                for (int y = 0; y < height; y++) {
                    if (y == 0 || lineByRow[y] != lineByRow[y - 1]) {
                        double delay = stagger * lineByRow[y] / Math.Max(1, lineCount - 1);
                        double progress = Ease((elapsed - delay) / rise);
                        baseRow = top + (int)Math.Round(Math.Min(22, H - top - height) * (1 - progress));
                        fade = (uint)(256 * progress);
                    }
                    if (fade == 0) continue;
                    uint* row = target + (baseRow + y) * W + left;
                    uint* text = note + y * width;
                    for (int x = 0; x < width; x++) {
                        uint alpha = (text[x] >> 24) * fade / 255;
                        if (alpha > 0) row[x] = Mix(row[x], text[x], alpha);
                    }
                }
            }
        }

        // A short amber exposure at one edge of the negative. Apply before
        // compositing the captions so letters keep their original contrast.
        uint[] Exposure(int t) {
            double entry = index == 0 ? 1 - Ease(t / 14.0)
                                      : fadeIn == 0 ? 0 : 1 - Ease(t / (double)fadeIn);
            double exit = fadeOut == 0 ? 0 : Ease((t + 1 - duration + fadeOut) / (double)fadeOut);
            double power = Math.Max(entry, exit);
            if (power < .02) return null;
            var light = new uint[420];
            for (int x = 0; x < light.Length; x++) {
                double falloff = 1 - x / (double)light.Length;
                light[x] = (uint)(60 * power * falloff * falloff);
            }
            return light;
        }

        public void Draw(int t, uint[] dst) {
            if (editorial) {
                DrawPrint(t, dst);
                return;
            }
            double f = (double)t / Math.Max(1, duration - 1);
            double p = 0.5 * (f + Ease(f));
            if (index % 3 == 2) p = 1 - p;
            bool full = height < 222;
            double zoom = 1 + (index == 0 && height == 0 ? .021 : full ? .035 : .017) * p;
            double cx = full ? .5 : left > 950 ? .4 : .6;
            if (film) {
                // Small overscan keeps the film perforations and frame numbers visible.
                zoom = 1.019;
                cx = .16 + .68 * (index % 2 == 0 ? p : 1 - p);
            }
            uint[] light = film ? Exposure(t) : null;
            bool fromLeft = ((t < fadeIn ? index : index + 1) % 2 == 0);
            // Leave one edge pixel for the bilinear sampling kernel.
            double dx = (W - 1.01) / W / zoom, dy = (H - 1.01) / H / zoom;
            int x0 = (int)((W - 1.01 - W * dx) * cx * 65536);
            int y0 = (int)((H - 1.01 - H * dy) * .48 * 65536);
            int sx = (int)(dx * 65536), sy = (int)(dy * 65536);

            double available = Math.Max(1, duration - .5 * (fadeIn + fadeOut));
            double ramp = Math.Min(7, available * .33);
            double alpha = Ease((t + 1 - fadeIn * .36) / ramp);
            if (fadeOut > 0) alpha *= Ease((duration - fadeOut * .48 - t) / ramp);
            uint fade = (uint)(alpha * 256);
            double writeTime = Math.Min(available * .45, height > 550 ? 15 : height < 120 ? 5 : 11);
            int reveal = film ? width + 90 : (int)(Ease((t + 1 - fadeIn * .42) / writeTime) * (width + 90));

            Parallel.For(0, 12, workers, block => {
                fixed (uint* src = background, d0 = dst, note = annotation) {
                    for (int y = block * (H / 12); y < (block + 1) * (H / 12); y++) {
                        int yi = y0 + sy * y;
                        uint* row = src + W * (yi >> 16);
                        uint v = (uint)(yi >> 8) & 255;
                        uint* d = d0 + y * W;
                        for (int x = 0, xi = x0; x < W; x++, xi += sx) {
                            int k = xi >> 16;
                            uint u = (uint)(xi >> 8) & 255;
                            d[x] = Mix(Mix(row[k], row[k + 1], u), Mix(row[k + W], row[k + W + 1], u), v);
                        }
                        if (light != null) {
                            uint warmth = (uint)(128 + 128 * Math.Sin(y * Math.PI / H));
                            for (int x = 0; x < light.Length; x++) {
                                int dest = fromLeft ? x : W - 1 - x;
                                d[dest] = Mix(d[dest], 0xff8740u, (warmth * light[x]) >> 8);
                            }
                        }
                        if (fade > 0 && y >= top && y < top + height) {
                            uint* text = note + (y - top) * width;
                            for (int x = 0; x < width && x < reveal; x++) {
                                uint val = text[x];
                                uint opacity = (val >> 24) * fade / 255;
                                if (opacity == 0) continue;
                                if (reveal - x < 90) opacity = opacity * (uint)(reveal - x) / 90;
                                d[x + left] = Mix(d[x + left], val, opacity);
                            }
                        }
                    }
                }
            });
        }
    }

    static void Slide(double p) {
        // The incoming page follows a crisp left-moving edge. A restrained
        // parallax offset avoids an abrupt full-width translation of the text.
        int edge = (int)Math.Round((1 - p) * W);
        int outgoing = Math.Min(W - edge, (int)Math.Round(p * 48));
        int incoming = Math.Min(edge, (int)Math.Round((1 - p) * 92));
        Parallel.For(0, 12, workers, block => {
            for (int y = block * (H / 12); y < (block + 1) * (H / 12); y++) {
                int row = y * W;
                Array.Copy(current, row + edge - incoming, current, row + edge, W - edge);
                Array.Copy(previous, row + outgoing, current, row, edge);
            }
        });
    }

    static void Blend(uint fade, bool toBlack) {
        Parallel.For(0, 8, workers, block => {
            fixed (uint* old = previous, dst = current) {
                int end = (block + 1) * (N / 8);
                for (int i = block * (N / 8); i < end; i++)
                    dst[i] = Mix(toBlack ? 0u : old[i], dst[i], fade);
            }
        });
    }

    static int Main(string[] args) {
        CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        int i = 0;
        try {
            string[] rows = File.ReadAllLines(args[0]);
            byte[] buffer = new byte[N * 4];
            int count = 0;
            Page before = null;
            using (Stream output = Console.OpenStandardOutput()) {
                for (; i < rows.Length; i++) {
                    var page = new Page(i, rows[i]);
                    int length = page.duration - page.fadeOut;
                    int ending = i == rows.Length - 1 ? Math.Min(58, (length - page.fadeIn) / 3) : 0;
                    for (int t = 0; t < length; t++) {
                        page.Draw(t, current);
                        if (before != null && t < page.fadeIn) {
                            before.Draw(before.duration - page.fadeIn + t, previous);
                            double p = Ease((t + .5) / page.fadeIn);
                            if (page.editorial) Slide(p);
                            else Blend((uint)(256 * p), false);
                        }
                        if (length - t <= ending)
                            Blend((uint)(256 * Ease((double)(length - t - 1) / ending)), true);
                        Buffer.BlockCopy(current, 0, buffer, 0, buffer.Length);
                        output.Write(buffer, 0, buffer.Length);
                        if (++count % 15 == 0 || t == length - 1) Console.Error.WriteLine(count);
                    }
                    before = page;
                }
            }
            return 0;
        } catch (Exception ex) {
            Console.Error.WriteLine("Page {0}: {1}", i + 1, ex.Message);
            return 1;
        }
    }
}
