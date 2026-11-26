// Synthetic-DDS regression test for the CPU decoder: DXT1/DXT3/DXT5 payloads
// are written with both FourCC and numeric D3DFMT format codes, then decoded
// and checked texel-by-texel. Guards two historical bugs: DXT3/DXT5 alpha
// being overwritten by the DXT1 colour pass, and numeric-format files
// dispatching to no decoder (zeroed pixels).
#include "material.h"

#include <cstdint>
#include <cstdio>
#include <fstream>
#include <filesystem>
#include <string>
#include <vector>

#pragma pack(push, 1)
struct DDS_PF {
    uint32_t size, flags, fourCC, bits, r, g, b, a;
};
struct DDS_HDR {
    uint32_t size, flags, height, width, pitch, depth, mips, reserved1[11];
    DDS_PF pf;
    uint32_t caps, caps2, caps3, caps4, reserved2;
};
#pragma pack(pop)

static constexpr uint32_t FOURCC_DXT1 = 0x31545844;  // "DXT1"
static constexpr uint32_t FOURCC_DXT3 = 0x33545844;  // "DXT3"
static constexpr uint32_t FOURCC_DXT5 = 0x35545844;  // "DXT5"
static constexpr uint32_t D3DFMT_DXT1 = 4;
static constexpr uint32_t D3DFMT_DXT3 = 6;
static constexpr uint32_t D3DFMT_DXT5 = 8;

static void wr16(std::vector<uint8_t>& v, uint16_t x) {
    v.push_back(uint8_t(x));
    v.push_back(uint8_t(x >> 8));
}

static std::string writeDDS(const char* name, uint32_t format,
                            const std::vector<uint8_t>& payload) {
    const std::string path =
        (std::filesystem::temp_directory_path() / (std::string("dds_decode_") + name + ".dds")).string();
    DDS_HDR h{};
    h.size = 124;
    h.flags = 0x00081007;
    h.height = 4;
    h.width = 4;
    h.pitch = uint32_t(payload.size());
    h.mips = 1;
    h.pf.size = 32;
    h.pf.flags = 0x4;
    h.pf.fourCC = format;
    h.caps = 0x1000;

    std::ofstream f(path, std::ios::binary);
    uint32_t magic = 0x20534444;  // "DDS "
    f.write(reinterpret_cast<const char*>(&magic), 4);
    f.write(reinterpret_cast<const char*>(&h), sizeof(h));
    f.write(reinterpret_cast<const char*>(payload.data()), payload.size());
    return path;
}

// One colour block: c0 = red, c1 = blue, all indices 0 → solid red.
static std::vector<uint8_t> dxt1RedBlock() {
    std::vector<uint8_t> b;
    wr16(b, 0xF800);
    wr16(b, 0x001F);
    b.push_back(0); b.push_back(0); b.push_back(0); b.push_back(0);
    return b;
}

// a0=255, a1=0 → index 2 uses the rounded form (6*a0 + a1 + 3)/7 = 219.
static std::vector<uint8_t> dxt5RedAlpha2Block() {
    std::vector<uint8_t> b;
    b.push_back(255);
    b.push_back(0);
    uint64_t idx = 0;
    for (int i = 0; i < 16; ++i) idx |= uint64_t(2) << (3 * i);
    for (int i = 0; i < 6; ++i) b.push_back(uint8_t(idx >> (8 * i)));
    std::vector<uint8_t> colour = dxt1RedBlock();
    b.insert(b.end(), colour.begin(), colour.end());
    return b;
}

// Pixel (0,0) alpha = 0; every other 4-bit alpha = 15.
static std::vector<uint8_t> dxt3RedAlphaBlock() {
    std::vector<uint8_t> b;
    b.push_back(0xF0);
    b.push_back(0xFF); b.push_back(0xFF); b.push_back(0xFF);
    b.push_back(0xFF); b.push_back(0xFF); b.push_back(0xFF);
    b.push_back(0xFF);
    std::vector<uint8_t> colour = dxt1RedBlock();
    b.insert(b.end(), colour.begin(), colour.end());
    return b;
}

static int failures = 0;
static void checkPixel(const char* label, const ImageTexture& t, int x, int y,
                       int r, int g, int b, int a) {
    if (t.getData() == nullptr || x >= t.getWidth() || y >= t.getHeight()) {
        std::printf("%-28s px(%d,%d) = <no data>  FAIL\n", label, x, y);
        ++failures;
        return;
    }
    const uint8_t* p = t.getData() + (size_t(y) * size_t(t.getWidth()) + size_t(x)) * 4;
    const bool ok = p[0] == r && p[1] == g && p[2] == b && p[3] == a;
    std::printf("%-28s px(%d,%d) = %3d,%3d,%3d,%3d  %s\n", label, x, y,
                p[0], p[1], p[2], p[3], ok ? "PASS" : "FAIL");
    if (!ok) ++failures;
}

static void loadAndCheck(const char* label, const char* file, uint32_t format,
                         const std::vector<uint8_t>& payload,
                         int x, int y, int r, int g, int b, int a) {
    const std::string path = writeDDS(file, format, payload);
    ImageTexture tex;
    if (!tex.loadDDS(path)) {
        std::printf("%-28s loadDDS failed  FAIL\n", label);
        ++failures;
    } else {
        checkPixel(label, tex, x, y, r, g, b, a);
    }
    std::error_code ec;
    std::filesystem::remove(path, ec);
}

int main() {
    const std::vector<uint8_t> dxt1 = dxt1RedBlock();
    const std::vector<uint8_t> dxt3 = dxt3RedAlphaBlock();
    const std::vector<uint8_t> dxt5 = dxt5RedAlpha2Block();
    if (dxt1.size() != 8 || dxt3.size() != 16 || dxt5.size() != 16) {
        std::printf("fixture block sizes: DXT1=%zu DXT3=%zu DXT5=%zu (expected 8/16/16)\n",
                    dxt1.size(), dxt3.size(), dxt5.size());
        return 1;
    }

    loadAndCheck("DXT1 FourCC", "dxt1_cc", FOURCC_DXT1, dxt1, 0, 0, 255, 0, 0, 255);
    loadAndCheck("DXT1 D3DFMT enum", "dxt1_fmt", D3DFMT_DXT1, dxt1, 0, 0, 255, 0, 0, 255);
    loadAndCheck("DXT3 FourCC alpha", "dxt3_cc", FOURCC_DXT3, dxt3, 0, 0, 255, 0, 0, 0);
    loadAndCheck("DXT3 FourCC alpha", "dxt3_cc", FOURCC_DXT3, dxt3, 1, 0, 255, 0, 0, 255);
    loadAndCheck("DXT3 D3DFMT enum", "dxt3_fmt", D3DFMT_DXT3, dxt3, 0, 0, 255, 0, 0, 0);
    loadAndCheck("DXT5 FourCC alpha", "dxt5_cc", FOURCC_DXT5, dxt5, 0, 0, 255, 0, 0, 219);
    loadAndCheck("DXT5 FourCC alpha", "dxt5_cc", FOURCC_DXT5, dxt5, 3, 3, 255, 0, 0, 219);
    loadAndCheck("DXT5 D3DFMT enum", "dxt5_fmt", D3DFMT_DXT5, dxt5, 0, 0, 255, 0, 0, 219);

    if (failures) {
        std::printf("FAILURES: %d\n", failures);
        return 1;
    }
    std::printf("ALL PASS\n");
    return 0;
}