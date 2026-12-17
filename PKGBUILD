pkgname=oats
pkgver=0.1.0
pkgrel=1
pkgdesc="Meeting notes with local recording and Granola sync"
arch=(x86_64 aarch64)
license=(MIT)
depends=(webkit2gtk-4.1 python-requests pipewire pipewire-audio pipewire-pulse libpulse libnotify libsecret openssh xdg-utils)
depends_aarch64=(vulkan-icd-loader)
makedepends=(rust nodejs typescript librsvg cmake)
makedepends_aarch64=(vulkan-headers shaderc)
source=("whisper.tar.gz::https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v1.8.3"
        "base.bin::https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin")
sha256sums=('870ba21409cdf66697dc4db15ebdb13bc67037d76c7cc63756c81471d8f1731a'
            'a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002')
options=(!debug !lto)

build() {
    local flags=(-DGGML_NATIVE=ON)
    if [[ $CARCH == aarch64 ]]; then
        flags=(-DGGML_NATIVE=OFF -DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod+fp16 -DGGML_VULKAN=ON)
    fi
    cmake -S whisper.cpp-1.8.3 -B cli -DBUILD_SHARED_LIBS=OFF -DWHISPER_BUILD_TESTS=OFF \
        -DCMAKE_BUILD_TYPE=Release "${flags[@]}"
    cmake --build cli --target whisper-cli -j4
    cd "$startdir"
    bash build.sh
}

check() {
    cd "$startdir"
    /usr/bin/python -m unittest -v
}

package() {
    install -Dm755 cli/bin/whisper-cli "$pkgdir/usr/lib/oats/whisper-cli"
    install -Dm644 base.bin "$pkgdir/usr/lib/oats/base.bin"
    install -Dm644 whisper.cpp-1.8.3/LICENSE "$pkgdir/usr/share/licenses/oats/whisper.cpp"
    cd "$startdir"
    install -Dm755 target/release/oats "$pkgdir/usr/bin/oats"
    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/oats/LICENSE"
    install -m644 audio.py granola.py remote.py "$pkgdir/usr/lib/oats/"
    install -Dm644 oats.desktop "$pkgdir/usr/share/applications/oats.desktop"
    install -Dm644 oats.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/oats.svg"
    if [[ $CARCH == x86_64 ]]; then
        install -Dm644 oats-whisper.service "$pkgdir/usr/lib/systemd/user/oats-whisper.service"
    fi
}
