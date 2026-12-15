// A quiet Matplot++ backend. Only finite numeric series cross stdin/stdout.
// No command strings, user paths, or GUI / gnuplot subprocesses are needed.
#include <matplot/matplot.h>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <limits>

namespace {
struct WebPaths final : matplot::backend::backend_interface {
    unsigned width() override { return 800; }
    unsigned height() override { return 400; }
    void draw_path(const std::vector<double>& xs, const std::vector<double>& ys,
                   const std::array<float,4>&) override {
        if (xs.size()!=ys.size()) throw std::runtime_error("inconsistent path");
        std::cout << '[';
        for (size_t i=0; i<xs.size(); ++i) {
            if (!std::isfinite(xs[i]) || !std::isfinite(ys[i]))
                throw std::runtime_error("invalid transform");
            if (i) std::cout << ',';
            std::cout << '[' << xs[i] << ',' << height()-ys[i] << ']';
        }
        std::cout << ']';
    }
};
}

int main() {
    double left, right, low, high;
    int count;
    if (!(std::cin >> left >> right >> low >> high >> count) ||
        !(left<right && low<high) || !std::isfinite(right-left) ||
        !std::isfinite(high-low) || count<1 || count>32) return 2;
    auto fig=std::make_shared<matplot::figure_type>(true);
    fig->backend(std::make_shared<WebPaths>());
    auto ax=fig->add_axes(std::array<float,4>{0,0,1,1});
    std::cout << std::fixed << std::setprecision(5) << '[';
    int budget=40000;
    for (int k=0; k<count; ++k) {
        int n;
        if (!(std::cin >> n) || n<1 || n>budget) return 2;
        budget-=n;
        std::vector<double> x(n),y(n);
        for (int i=0; i<n; ++i) {
            if (!(std::cin>>x[i]>>y[i]) || !(left<=x[i] && x[i]<=right &&
                                             low<=y[i] && y[i]<=high)) return 2;
        }
        auto trace=ax->plot(x,y);
        ax->xlim({left,right});
        ax->ylim({low,high});
        if (k) std::cout << ',';
        trace->run_draw_commands();
    }
    std::cout << "]\n";
    return std::cout ? 0 : 3;
}
