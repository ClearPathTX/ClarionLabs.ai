"use client";

import { motion } from "framer-motion";
import {
  Check,
  X,
  ArrowRight,
  Zap,
  Building2,
  Crown,
  MessageSquare,
  HelpCircle,
} from "lucide-react";
import { LinkButton } from "@/components/ui/LinkButton";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";

const fadeInUp = {
  initial: { opacity: 0, y: 20 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.5 },
};

const plans = [
  {
    name: "Starter",
    icon: Zap,
    description: "Perfect for single-facility operations getting started with AI analytics.",
    price: "$499",
    period: "/month",
    popular: false,
    features: [
      { name: "1 Google Ads account", included: true },
      { name: "Up to 5 campaigns", included: true },
      { name: "AI Marketing Analyst", included: true },
      { name: "Basic dashboards", included: true },
      { name: "Email support", included: true },
      { name: "30-day data retention", included: true },
      { name: "ML call predictions", included: false },
      { name: "CRM integration", included: false },
      { name: "Custom reports", included: false },
      { name: "Dedicated success manager", included: false },
    ],
    cta: "Start Free Trial",
    ctaVariant: "outline" as const,
  },
  {
    name: "Professional",
    icon: Building2,
    description: "For growing organizations with multiple facilities and campaigns.",
    price: "$999",
    period: "/month",
    popular: true,
    features: [
      { name: "3 Google Ads accounts", included: true },
      { name: "Up to 25 campaigns", included: true },
      { name: "AI Marketing Analyst", included: true },
      { name: "Advanced dashboards", included: true },
      { name: "Priority support", included: true },
      { name: "120-day data retention", included: true },
      { name: "ML call predictions", included: true },
      { name: "CRM integration", included: true },
      { name: "Custom reports", included: false },
      { name: "Dedicated success manager", included: false },
    ],
    cta: "Start Free Trial",
    ctaVariant: "primary" as const,
  },
  {
    name: "Enterprise",
    icon: Crown,
    description: "Full-featured solution for large networks and enterprise organizations.",
    price: "Custom",
    period: "",
    popular: false,
    features: [
      { name: "Unlimited Google Ads accounts", included: true },
      { name: "Unlimited campaigns", included: true },
      { name: "AI Marketing Analyst", included: true },
      { name: "Custom dashboards", included: true },
      { name: "24/7 phone support", included: true },
      { name: "Unlimited data retention", included: true },
      { name: "ML call predictions", included: true },
      { name: "CRM integration", included: true },
      { name: "Custom reports", included: true },
      { name: "Dedicated success manager", included: true },
    ],
    cta: "Contact Sales",
    ctaVariant: "outline" as const,
  },
];

const faqs = [
  {
    question: "Is there a free trial?",
    answer:
      "Yes! All plans include a 14-day free trial with full access to features. No credit card required to start.",
  },
  {
    question: "Can I change plans later?",
    answer:
      "Absolutely. You can upgrade or downgrade at any time. Changes take effect at your next billing cycle.",
  },
  {
    question: "What payment methods do you accept?",
    answer:
      "We accept all major credit cards, ACH transfers, and can invoice for annual Enterprise contracts.",
  },
  {
    question: "Is there a setup fee?",
    answer:
      "No setup fees for Starter and Professional plans. Enterprise implementations may include onboarding services.",
  },
  {
    question: "Do you offer annual discounts?",
    answer:
      "Yes, annual billing saves you 20% compared to monthly billing on all plans.",
  },
  {
    question: "What happens to my data if I cancel?",
    answer:
      "You can export all your data at any time. After cancellation, we retain your data for 30 days before deletion.",
  },
];

export default function PricingPage() {
  return (
    <div className="overflow-hidden">
      {/* Hero Section */}
      <section className="relative py-20 lg:py-28 bg-gradient-radial">
        <div className="absolute inset-0 overflow-hidden">
          <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-cyan/10 rounded-full blur-3xl" />
          <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-primary/10 rounded-full blur-3xl" />
        </div>

        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="text-center max-w-3xl mx-auto"
          >
            <Badge variant="cyan" className="mb-6">
              Pricing
            </Badge>
            <h1 className="text-4xl sm:text-5xl font-bold mb-6">
              Simple, Transparent{" "}
              <span className="text-gradient">Pricing</span>
            </h1>
            <p className="text-lg text-foreground-muted mb-8">
              Choose the plan that fits your organization. All plans include a
              14-day free trial.
            </p>
          </motion.div>
        </div>
      </section>

      {/* Pricing Cards */}
      <section className="py-20 lg:py-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid md:grid-cols-3 gap-8">
            {plans.map((plan, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
                className="relative"
              >
                {plan.popular && (
                  <div className="absolute -top-4 left-1/2 -translate-x-1/2 z-10">
                    <Badge variant="cyan" className="shadow-lg glow-sm">
                      Most Popular
                    </Badge>
                  </div>
                )}
                <Card
                  variant={plan.popular ? "glass" : "default"}
                  hover={false}
                  glow={plan.popular}
                  className={`h-full flex flex-col ${
                    plan.popular ? "border-cyan/50" : ""
                  }`}
                >
                  <CardHeader className="text-center pb-6 border-b border-white/10">
                    <div className="w-14 h-14 rounded-full bg-cyan/10 flex items-center justify-center mx-auto mb-4">
                      <plan.icon className="w-7 h-7 text-cyan" />
                    </div>
                    <CardTitle className="text-2xl">{plan.name}</CardTitle>
                    <CardDescription className="mt-2">
                      {plan.description}
                    </CardDescription>
                    <div className="mt-6">
                      <span className="text-4xl font-bold">{plan.price}</span>
                      <span className="text-foreground-muted">{plan.period}</span>
                    </div>
                  </CardHeader>
                  <CardContent className="flex-1 flex flex-col pt-6">
                    <ul className="space-y-4 flex-1">
                      {plan.features.map((feature, i) => (
                        <li key={i} className="flex items-center gap-3">
                          {feature.included ? (
                            <Check className="w-5 h-5 text-cyan shrink-0" />
                          ) : (
                            <X className="w-5 h-5 text-foreground-muted/50 shrink-0" />
                          )}
                          <span
                            className={
                              feature.included
                                ? "text-foreground"
                                : "text-foreground-muted/50"
                            }
                          >
                            {feature.name}
                          </span>
                        </li>
                      ))}
                    </ul>
                    <div className="mt-8">
                      <LinkButton
                        href="/contact"
                        variant={plan.ctaVariant}
                        glow={plan.popular}
                        className="w-full"
                      >
                        {plan.cta}
                        <ArrowRight className="w-4 h-4 ml-2" />
                      </LinkButton>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Feature Comparison */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-12"
          >
            <Badge variant="cyan" className="mb-4">
              Compare Plans
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              All Plans Include
            </h2>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
          >
            <Card variant="glass" hover={false}>
              <CardContent className="p-8">
                <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
                  {[
                    "HIPAA Compliance",
                    "SSL Encryption",
                    "Daily Backups",
                    "API Access",
                    "Data Export",
                    "Multi-user Access",
                    "Google Ads Integration",
                    "Real-time Dashboards",
                    "Mobile Access",
                  ].map((feature, index) => (
                    <div key={index} className="flex items-center gap-3">
                      <Check className="w-5 h-5 text-cyan shrink-0" />
                      <span>{feature}</span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </motion.div>
        </div>
      </section>

      {/* FAQ Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-12"
          >
            <Badge variant="cyan" className="mb-4">
              <HelpCircle className="w-3 h-3 mr-1" />
              FAQ
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Frequently Asked <span className="text-gradient">Questions</span>
            </h2>
          </motion.div>

          <div className="space-y-4">
            {faqs.map((faq, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 10 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.05 }}
              >
                <Card variant="glass" hover={false}>
                  <CardContent className="p-6">
                    <h3 className="font-semibold mb-2">{faq.question}</h3>
                    <p className="text-foreground-muted text-sm">{faq.answer}</p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="py-20 lg:py-28 bg-gradient-radial">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
          >
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Still Have <span className="text-gradient">Questions</span>?
            </h2>
            <p className="text-foreground-muted mb-8 max-w-2xl mx-auto">
              Talk to our team to find the right plan for your organization.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
              <LinkButton href="/contact" variant="primary" size="lg" glow>
                <MessageSquare className="w-5 h-5 mr-2" />
                Talk to Sales
              </LinkButton>
              <LinkButton href="/contact" variant="outline" size="lg">
                Schedule a Demo
              </LinkButton>
            </div>
          </motion.div>
        </div>
      </section>
    </div>
  );
}
