"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import {
  Mail,
  Phone,
  MapPin,
  Clock,
  Send,
  Calendar,
  CheckCircle,
  MessageSquare,
  Building2,
} from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Input, Textarea } from "@/components/ui/Input";

const fadeInUp = {
  initial: { opacity: 0, y: 20 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.5 },
};

const contactInfo = [
  {
    icon: Mail,
    label: "Email",
    value: "hello@clarionlab.ai",
    href: "mailto:hello@clarionlab.ai",
  },
  {
    icon: Phone,
    label: "Phone",
    value: "1-800-123-4567",
    href: "tel:+18001234567",
  },
  {
    icon: MapPin,
    label: "Address",
    value: "San Francisco, CA",
    href: null,
  },
  {
    icon: Clock,
    label: "Hours",
    value: "Mon-Fri 9am-6pm PT",
    href: null,
  },
];

const benefits = [
  "Personalized demo of ClarionLabs.AI features",
  "Custom ROI analysis for your facility",
  "Integration assessment with your tools",
  "Pricing tailored to your needs",
  "No obligation consultation",
];

export default function ContactPage() {
  const [formState, setFormState] = useState({
    firstName: "",
    lastName: "",
    email: "",
    company: "",
    phone: "",
    message: "",
    interest: "demo",
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSubmitted, setIsSubmitted] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);

    // Simulate form submission
    await new Promise((resolve) => setTimeout(resolve, 1500));

    setIsSubmitting(false);
    setIsSubmitted(true);
  };

  const handleChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>
  ) => {
    setFormState((prev) => ({
      ...prev,
      [e.target.name]: e.target.value,
    }));
  };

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
              <Calendar className="w-3 h-3 mr-1" />
              Schedule a Demo
            </Badge>
            <h1 className="text-4xl sm:text-5xl font-bold mb-6">
              Let&apos;s Transform Your{" "}
              <span className="text-gradient">Marketing Analytics</span>
            </h1>
            <p className="text-lg text-foreground-muted">
              See how ClarionLabs.AI can help your behavioral health facility
              optimize marketing spend and increase admissions.
            </p>
          </motion.div>
        </div>
      </section>

      {/* Contact Form Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid lg:grid-cols-2 gap-12">
            {/* Form */}
            <motion.div
              initial={{ opacity: 0, x: -20 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true }}
            >
              <Card variant="glass" hover={false}>
                <CardHeader>
                  <CardTitle className="text-2xl">Request a Demo</CardTitle>
                </CardHeader>
                <CardContent>
                  {isSubmitted ? (
                    <motion.div
                      initial={{ opacity: 0, scale: 0.95 }}
                      animate={{ opacity: 1, scale: 1 }}
                      className="text-center py-12"
                    >
                      <div className="w-16 h-16 rounded-full bg-cyan/10 flex items-center justify-center mx-auto mb-6">
                        <CheckCircle className="w-8 h-8 text-cyan" />
                      </div>
                      <h3 className="text-2xl font-bold mb-2">Thank You!</h3>
                      <p className="text-foreground-muted mb-6">
                        We&apos;ve received your request. Our team will contact you
                        within 24 hours to schedule your demo.
                      </p>
                      <Button
                        variant="outline"
                        onClick={() => {
                          setIsSubmitted(false);
                          setFormState({
                            firstName: "",
                            lastName: "",
                            email: "",
                            company: "",
                            phone: "",
                            message: "",
                            interest: "demo",
                          });
                        }}
                      >
                        Submit Another Request
                      </Button>
                    </motion.div>
                  ) : (
                    <form onSubmit={handleSubmit} className="space-y-6">
                      <div className="grid sm:grid-cols-2 gap-4">
                        <Input
                          label="First Name"
                          name="firstName"
                          value={formState.firstName}
                          onChange={handleChange}
                          placeholder="John"
                          required
                        />
                        <Input
                          label="Last Name"
                          name="lastName"
                          value={formState.lastName}
                          onChange={handleChange}
                          placeholder="Smith"
                          required
                        />
                      </div>

                      <Input
                        label="Work Email"
                        name="email"
                        type="email"
                        value={formState.email}
                        onChange={handleChange}
                        placeholder="john@company.com"
                        required
                      />

                      <Input
                        label="Company / Facility Name"
                        name="company"
                        value={formState.company}
                        onChange={handleChange}
                        placeholder="Wellness Recovery Center"
                        required
                      />

                      <Input
                        label="Phone Number"
                        name="phone"
                        type="tel"
                        value={formState.phone}
                        onChange={handleChange}
                        placeholder="(555) 123-4567"
                      />

                      <div>
                        <label className="block text-sm font-medium text-foreground mb-2">
                          I&apos;m interested in
                        </label>
                        <select
                          name="interest"
                          value={formState.interest}
                          onChange={handleChange}
                          className="w-full px-4 py-3 rounded-lg bg-surface border border-white/10 text-foreground focus:outline-none focus:border-cyan focus:ring-1 focus:ring-cyan transition-all duration-200"
                        >
                          <option value="demo">Product Demo</option>
                          <option value="pricing">Pricing Information</option>
                          <option value="enterprise">Enterprise Solutions</option>
                          <option value="partnership">Partnership Opportunities</option>
                          <option value="other">Other</option>
                        </select>
                      </div>

                      <Textarea
                        label="Message (Optional)"
                        name="message"
                        value={formState.message}
                        onChange={handleChange}
                        placeholder="Tell us about your marketing challenges..."
                        rows={4}
                      />

                      <Button
                        type="submit"
                        variant="primary"
                        size="lg"
                        glow
                        className="w-full"
                        disabled={isSubmitting}
                      >
                        {isSubmitting ? (
                          <>
                            <div className="w-5 h-5 border-2 border-background/30 border-t-background rounded-full animate-spin mr-2" />
                            Sending...
                          </>
                        ) : (
                          <>
                            <Send className="w-5 h-5 mr-2" />
                            Request Demo
                          </>
                        )}
                      </Button>

                      <p className="text-xs text-foreground-muted text-center">
                        By submitting this form, you agree to our{" "}
                        <a href="/privacy" className="text-cyan hover:underline">
                          Privacy Policy
                        </a>
                        .
                      </p>
                    </form>
                  )}
                </CardContent>
              </Card>
            </motion.div>

            {/* Info Side */}
            <motion.div
              initial={{ opacity: 0, x: 20 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true }}
              className="space-y-8"
            >
              {/* What You'll Get */}
              <div>
                <h2 className="text-2xl font-bold mb-6">
                  What You&apos;ll Get
                </h2>
                <ul className="space-y-4">
                  {benefits.map((benefit, index) => (
                    <li key={index} className="flex items-start gap-3">
                      <CheckCircle className="w-5 h-5 text-cyan shrink-0 mt-0.5" />
                      <span className="text-foreground-muted">{benefit}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {/* Contact Info */}
              <Card variant="glass" hover={false}>
                <CardHeader>
                  <CardTitle className="text-lg">Contact Information</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="space-y-4">
                    {contactInfo.map((info, index) => (
                      <div key={index} className="flex items-center gap-4">
                        <div className="w-10 h-10 rounded-lg bg-cyan/10 flex items-center justify-center shrink-0">
                          <info.icon className="w-5 h-5 text-cyan" />
                        </div>
                        <div>
                          <div className="text-sm text-foreground-muted">
                            {info.label}
                          </div>
                          {info.href ? (
                            <a
                              href={info.href}
                              className="font-medium hover:text-cyan transition-colors"
                            >
                              {info.value}
                            </a>
                          ) : (
                            <div className="font-medium">{info.value}</div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>

              {/* Quick Stats */}
              <Card variant="glass" hover={false}>
                <CardContent className="py-6">
                  <div className="grid grid-cols-2 gap-6 text-center">
                    <div>
                      <div className="text-3xl font-bold text-cyan mb-1">
                        24hr
                      </div>
                      <div className="text-sm text-foreground-muted">
                        Response Time
                      </div>
                    </div>
                    <div>
                      <div className="text-3xl font-bold text-cyan mb-1">
                        100+
                      </div>
                      <div className="text-sm text-foreground-muted">
                        Facilities Served
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </motion.div>
          </div>
        </div>
      </section>

      {/* Alternative Contact */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-12"
          >
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Other Ways to <span className="text-gradient">Connect</span>
            </h2>
          </motion.div>

          <div className="grid md:grid-cols-2 gap-6">
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
            >
              <Card variant="glass" className="h-full">
                <CardContent className="p-8 text-center">
                  <div className="w-14 h-14 rounded-full bg-cyan/10 flex items-center justify-center mx-auto mb-4">
                    <MessageSquare className="w-7 h-7 text-cyan" />
                  </div>
                  <h3 className="text-xl font-semibold mb-2">Live Chat</h3>
                  <p className="text-foreground-muted mb-4">
                    Chat with our team in real-time during business hours.
                  </p>
                  <Button variant="outline">Start Chat</Button>
                </CardContent>
              </Card>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ delay: 0.1 }}
            >
              <Card variant="glass" className="h-full">
                <CardContent className="p-8 text-center">
                  <div className="w-14 h-14 rounded-full bg-cyan/10 flex items-center justify-center mx-auto mb-4">
                    <Building2 className="w-7 h-7 text-cyan" />
                  </div>
                  <h3 className="text-xl font-semibold mb-2">Enterprise</h3>
                  <p className="text-foreground-muted mb-4">
                    Large organization? Let&apos;s discuss custom solutions.
                  </p>
                  <Button variant="outline">Contact Enterprise</Button>
                </CardContent>
              </Card>
            </motion.div>
          </div>
        </div>
      </section>
    </div>
  );
}
