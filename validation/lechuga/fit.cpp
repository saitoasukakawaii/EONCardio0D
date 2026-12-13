// Fast objective only. The reported waveforms are recomputed with the EON CLI.
// Solve the four-volume trapezoid equations by eliminating PV, PC, PA in
// that order, then imposing the two non-regurgitant valve laws analytically.
#include <algorithm>
#include <cmath>
#include <vector>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

extern "C" EXPORT void predict(const double* x, const double* f, int n, double* y) {
    const double rt=x[0], ra=x[1], rc=x[2], rv=x[3], ca=x[4];
    const double emax=x[5], emin=x[6], a=x[7], b=x[8];
    const double T=f[0], right=f[1], left=f[2], rp=f[3], cc=f[4], cv=f[5];
    const double H=T/(2*n), ga=H/ra, gc=H/rc, gv=H/rv;
    const double dv=1/(cv+gv+gc), wv=gc*dv;
    const double dc=1/(cc+ga+gc*(1-wv)), wc=ga*dc;
    const double da=1/(ca+ga*(1-wc));
    std::vector<double> E(n);
    for (int i=0; i<n; ++i) {
        const double t=(i+1)*T/n;
        const double z=t<a ? t/a : t<b ? (b-t)/(b-a) : 0;
        E[i]=emin+(emax-emin)*std::pow(std::sin(1.5707963267948966*z),2);
    }
    // B = V_stressed + H*dV/dt, initially evaluated at phase zero.
    const double qt0=std::max(0., (right-emin*f[6])/rt);
    const double qp0=std::max(0., (emin*f[6]-f[7])/rp);
    double u=f[6]+H*(qt0-qp0);
    double A=ca*f[7]+H*qp0-ga*(f[7]-f[8]);
    double C=cc*f[8]+ga*(f[7]-f[8])-gc*(f[8]-f[9]);
    double V=cv*f[9]+gc*(f[8]-f[9])-gv*(f[9]-left);
    for (int beat=1; beat<=40; ++beat) {
        for (int i=0; i<n; ++i) {
            const double v0=(V+gv*left)*dv, c0=(C+gc*v0)*dc, p0=(A+ga*c0)*da;
            const double e=E[i], p=e*u;
            double qt=std::max(0., (right-p)/(rt+H*e));
            double qp=std::max(0., (p+H*e*qt-p0)/(rp+H*(e+da)));
            if (qp>0 && (qt>0 || p-H*e*qp<right)) {
                // Both valves conduct. Eliminate qt from the pulmonary law.
                const double both=(p*rt+H*e*right)/(rt+H*e);
                qp=(both-p0)/(rp+H*(da+e*rt/(rt+H*e)));
                qt=std::max(0., (right-p+H*e*qp)/(rt+H*e));
            }
            const double pa=p0+da*H*qp, pc=c0+wc*pa, pv=v0+wv*pc;
            u+=2*H*(qt-qp);
            A=2*ca*pa-A;
            C=2*cc*pc-C;
            V=2*cv*pv-V;
            if (beat==40) { y[i]=pa; y[n+i]=qp; }
        }
    }
}
